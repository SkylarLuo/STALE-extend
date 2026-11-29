"""Additive saved-state readouts; frozen ingestion and native adapters stay intact.

Preparation runs real adapter query construction with an in-process capture client,
never a provider. Execution replays retrieval and verifies that construction before
submitting the reviewed payload. No legacy ingestion or slot replacement is used.
"""
import copy
from dataclasses import dataclass
import hashlib
import json

from .core import Memory, ObservationMethod, citation_diagnostic
from .evidence_triggered_review import VERSION as REVIEW, CONTROL
from .full_context_baselines import APPEND, LATEST
from .probe_saved_memory import restore

VERSION = 'budgeted_saved_readout_v1'
TOPK_APPEND = 'append_only_current_topk_v1'
TOPK_LATEST = 'latest_fact_current_topk_v1'
RANKING = ('legacy_temporal_priority_v1', 'similarity_only_v1')
NATIVE = 'native_expansion_v1'
CAPPED = 'source_attachment_cap_v1'
ARMS = (TOPK_APPEND, TOPK_LATEST, REVIEW, CONTROL)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def messages(system, payload, baseline):
    return [{'role': 'system', 'content': system},
            {'role': 'user', 'content': json.dumps(payload, ensure_ascii=not baseline)}]


def input_bytes(wire):
    # Matches the existing runtime's message serialization; excludes +64 estimate.
    return len(json.dumps(wire, ensure_ascii=False).encode('utf-8'))


@dataclass(frozen=True)
class Policy:
    name: str = NATIVE
    top_k: int = 8
    ranking: str = RANKING[0]
    source_cap: int = 8
    max_input_bytes: int = 24000

    def __post_init__(self):
        if self.name not in (NATIVE, CAPPED) or self.ranking not in RANKING:
            raise ValueError('Unknown versioned readout policy')
        if any(type(v) is not int or v <= 0 for v in (self.top_k, self.source_cap, self.max_input_bytes)):
            raise ValueError('Budgets must be positive integers')


class Capture:
    """Only captures local adapter construction. UNKNOWN is never an experiment answer."""
    def __init__(self):
        self.wire = None

    def call_json(self, system, payload, **kwargs):
        if self.wire is not None:
            raise ValueError('Expected exactly one answer-construction call')
        self.wire = [{'role': 'system', 'content': system}, {'role': 'user', 'content': payload}]
        return {'answer': 'UNKNOWN', 'evidence_ids': [], 'support_ids': []}

    def call_text(self, wire, **kwargs):
        if len(wire) != 2 or [r['role'] for r in wire] != ['system', 'user']:
            raise ValueError('Unexpected answer interface')
        self.call_json(wire[0]['content'], wire[1]['content'])
        return json.dumps({'answer': 'UNKNOWN', 'support_ids': []})


class RankTape:
    """Record or replay the existing local retriever; no remote embedding endpoint."""
    def __init__(self, retriever=None, tape=None):
        self.retriever, self.replay = retriever, tape is not None
        self.tape, self.position = copy.deepcopy(tape or []), 0

    def rank(self, *, query_text, candidates, text_getter, top_k):
        candidates = list(candidates)
        key = {'query': query_text, 'texts': [text_getter(c) for c in candidates], 'top_k': top_k}
        if self.replay:
            if self.position >= len(self.tape):
                raise ValueError('Retrieval replay exhausted')
            saved = self.tape[self.position]
            self.position += 1
            if saved['input'] != key:
                raise ValueError('Retrieval construction differs from prepared input')
            return [{'item': candidates[r['index']], 'score': r['score']} for r in saved['ranked']]
        rows = self.retriever.rank(query_text=query_text, candidates=candidates,
                                   text_getter=text_getter, top_k=top_k)
        positions = {id(c): i for i, c in enumerate(candidates)}
        self.tape.append({'input': key, 'ranked': [
            {'index': positions[id(r['item'])], 'score': r['score']} for r in rows]})
        return rows


def legacy_rank(eligible, method, probe, retriever, policy):
    """Reuse ObservationMethod.answer's ranking verbatim over CURRENT eligible rows.

    The shim has no extractor. Its view is already computed by the saved current
    FullContextMethod, including its replacement log and temporal eligibility.
    Its old answer prompt is captured/discarded; only selected IDs/scores are used.
    """
    if policy.ranking == 'similarity_only_v1':
        rows = retriever.rank(query_text=probe.model_query(), candidates=eligible,
                              text_getter=lambda m: m.text, top_k=policy.top_k) if eligible else []
        return [{'memory': r['item'].to_dict(), 'score': r['score']} for r in rows]
    capture = Capture()
    shim = ObservationMethod('append_only', None, capture, retriever, policy.top_k)
    shim.sessions, shim.naive_timezone = method.sessions, method.naive_timezone
    shim._memory_view = lambda as_of: copy.deepcopy(eligible)
    return shim.answer(probe)['retrieved_evidence']


def source_attachments(payload, baseline):
    if baseline:
        return [s for row in payload['evidence'] for s in row['memory']['source_evidence']]
    return payload['evidence']


def evidence_stats(payload, baseline):
    attached = source_attachments(payload, baseline)
    unique = {}
    for row in attached:
        if row['id'] in unique and row != unique[row['id']]:
            raise ValueError('Same source ID has conflicting attachment content')
        unique[row['id']] = row
    return {'evidence_records': len(payload['evidence']), 'source_attachments': len(attached),
            'unique_sources': len(unique), 'duplicate_attachments': len(attached) - len(unique),
            'source_ids': list(unique), 'source_text_chars_with_duplicates': sum(len(e['text']) for e in attached),
            'source_text_utf8_bytes_with_duplicates': sum(len(e['text'].encode('utf-8')) for e in attached),
            'candidate_count': len(payload.get('candidates', [])),
            'support_references': sum(len(b['support_ids']) for b in payload.get('candidates', [])),
            'trigger_count': len(payload.get('review_triggers', []))}


def disabled_payload(payload):
    value = copy.deepcopy(payload)
    for belief in value['candidates']:
        belief['status'] = 'usable'
    value['review_triggers'] = []
    return value


def prefix_payload(payload, count, baseline):
    value = copy.deepcopy(payload)
    value['evidence'] = value['evidence'][:count]
    if not baseline:
        available = {r['id'] for r in value['evidence']}
        value['candidates'] = [b for b in value['candidates'] if set(b['support_ids']) <= available]
        value['review_triggers'] = [c for c in value['review_triggers']
            if set(c['affected_source_ids'] + c['new_source_ids']) <= available]
    return value


def constrain(payload, system, baseline, policy):
    """Largest whole-record prefix. Dependency on/off use the SAME prefix.

    Count duplicates. No oracle, character slicing, source deduplication, or free
    claims/triggers whose referenced sources have been removed. Byte admission
    uses the larger of the enabled and disabled payloads at every prefix.
    """
    if policy.name == NATIVE:
        return copy.deepcopy(payload)
    chosen = prefix_payload(payload, 0, baseline)
    def fits(value):
        variants = [value] if baseline else [value, disabled_payload(value)]
        return (evidence_stats(value, baseline)['source_attachments'] <= policy.source_cap
                and all(input_bytes(messages(system, p, baseline)) <= policy.max_input_bytes for p in variants))
    if not fits(chosen):
        raise ValueError('Query and system overhead exceed input budget; no provider call permitted')
    for count in range(1, len(payload['evidence']) + 1):
        candidate = prefix_payload(payload, count, baseline)
        if not fits(candidate):
            break
        chosen = candidate
    return chosen


def prepare(source, probe, retriever, policy):
    """Restore final ingestion for one question and capture its real query path."""
    baseline = source.method in (APPEND, LATEST)
    capture, tape = Capture(), RankTape(retriever)
    method = restore(source, capture, tape)
    method.top_k = policy.top_k
    before = method.snapshot()
    retrieval_calls = []
    if not baseline:
        original = method.retrieve_evidence
        def traced(query, required=(), limit=None):
            required = list(required)
            selected = original(query, required, limit)
            retrieval_calls.append({'required_ids': required, 'ranked_fill_limit': policy.top_k if limit is None else limit,
                                    'returned_ids': [e['id'] for e in selected],
                                    'required_not_returned': sorted(set(required) - {e['id'] for e in selected})})
            return selected
        method.retrieve_evidence = traced
    construction = method.answer(probe)
    if capture.wire is None:
        raise ValueError('Adapter failed before query construction')
    original_wire = capture.wire
    system = original_wire[0]['content']
    original_payload = json.loads(original_wire[1]['content'])
    payload = copy.deepcopy(original_payload)
    ranking = []
    if baseline:
        eligible = [Memory(**r['memory']) for r in payload['evidence']]
        ranking = legacy_rank(eligible, method, probe, retriever, policy)
        payload['evidence'] = [{'memory': r['memory']} for r in ranking]
    native = copy.deepcopy(payload)
    public_sources = {e['id']: e for s in source.sessions for e in s.evidence()}
    if any(e != public_sources.get(e['id']) for e in source_attachments(native, baseline)):
        raise ValueError('Source attachment is not the complete original public source')
    final = constrain(native, system, baseline, policy)
    arm = TOPK_APPEND if source.method == APPEND else TOPK_LATEST if baseline else REVIEW
    def row(arm, incoming, selected, native_payload):
        wire = messages(system, selected, baseline)
        stats = evidence_stats(selected, baseline)
        stats.update(input_message_bytes=input_bytes(wire),
                     estimated_input_tokens=input_bytes(wire) + 64,
                     estimate_method='utf8_bytes_plus_64; NOT a provider token count',
                     provider_input_tokens=None, native=evidence_stats(native_payload, baseline),
                     omitted_evidence_ids=[(r['memory'] if baseline else r)['id'] for r in native_payload['evidence']
                         if (r['memory'] if baseline else r)['id'] not in
                         {(s['memory'] if baseline else s)['id'] for s in selected['evidence']}])
        support = {i for b in original_payload.get('candidates', []) for i in b['support_ids']}
        closure = set(retrieval_calls[0]['required_ids']) if retrieval_calls else set()
        first = set(retrieval_calls[0]['returned_ids']) if retrieval_calls else set()
        expanded = set(retrieval_calls[-1]['returned_ids']) - first if len(retrieval_calls) > 1 else set()
        stats['support_expansion'] = {'candidate_support_ids': sorted(support),
            'candidate_support_sources': len(support), 'update_closure_added_ids': sorted(closure - support),
            'required_closure_sources': len(closure), 'ranked_fill_added_ids': sorted(first - closure),
            'expansion_calls': max(0, len(retrieval_calls) - 1), 'expansion_added_ids': sorted(expanded),
            'final_sources_beyond_k': max(0, stats['unique_sources'] - policy.top_k)}
        return {'arm': arm, 'source_method': source.method, 'baseline': baseline,
                'probe': construction['probe'], 'policy': policy.__dict__,
                'source_snapshot_sha256': source.provenance['artifact_hashes'][source.provenance['snapshot']],
                'construction_wire': incoming, 'wire': wire, 'wire_sha256': digest(wire),
                'retrieval_tape': copy.deepcopy(tape.tape),
                'ranking': [{'id': r['memory']['id'], 'score': r['score']} for r in ranking],
                'retrieval_calls': retrieval_calls, 'accounting': stats,
                'construction_diagnostics': construction.get('dependency_diagnostics'),
                'ingestion_state_sha256': digest(before)}
    rows = [row(arm, original_wire, final, native)]
    if not baseline:
        control_original = messages(system, disabled_payload(original_payload), False)
        rows.append(row(CONTROL, control_original, disabled_payload(final), disabled_payload(native)))
        left, right = [json.loads(r['wire'][1]['content']) for r in rows]
        assert left['evidence'] == right['evidence']
        assert [(b['claim'], b['support_ids']) for b in left['candidates']] == [
               (b['claim'], b['support_ids']) for b in right['candidates']]
    return rows


class Gate:
    """Run frozen adapter parsing/cache behavior, but submit only reviewed input."""
    def __init__(self, row, llm):
        self.row, self.llm, self.used = row, llm, False

    def check(self, wire):
        if self.used or wire != self.row['construction_wire']:
            raise ValueError('Query construction differs from prepared artifact')
        self.used = True

    def call_json(self, system, payload, **kwargs):
        self.check([{'role': 'system', 'content': system}, {'role': 'user', 'content': payload}])
        return self.llm.call_json(self.row['wire'][0]['content'], self.row['wire'][1]['content'], **kwargs)

    def call_text(self, wire, **kwargs):
        self.check(wire)
        raw = self.llm.call_text(self.row['wire'], **kwargs)
        # Apply the frozen reference contract against final evidence before its
        # cache step. This prevents a citation to a removed native support source.
        parsed = raw
        if isinstance(parsed, str):
            parsed = parsed.strip()
            if parsed.startswith('```') and parsed.endswith('```'):
                parsed = '\n'.join(parsed.splitlines()[1:-1])
            parsed = json.loads(parsed)
        if isinstance(parsed, dict) and isinstance(parsed.get('support_ids'), list):
            allowed = {r['id'] for r in json.loads(self.row['wire'][1]['content'])['evidence']}
            if any(not isinstance(i, str) or i not in allowed for i in parsed['support_ids']):
                raise ValueError('Answer cites a source outside the final evidence budget')
        return raw


def execute_prepared(source, row, llm):
    from .data import Probe
    if digest(row['wire']) != row['wire_sha256']:
        raise ValueError('Prepared wire hash differs')
    gate, tape = Gate(row, llm), RankTape(tape=row['retrieval_tape'])
    method = restore(source, gate, tape)
    method.top_k = row['policy']['top_k']
    if digest(method.snapshot()) != row['ingestion_state_sha256']:
        raise ValueError('Ingestion state differs from preparation')
    if row['arm'] == CONTROL:
        method.review_enabled, method.name = False, CONTROL
        for belief in method.beliefs.values():
            belief['status'], belief['review_change_ids'] = 'usable', []
    before = method.snapshot()
    result = method.answer(Probe(**row['probe']))
    if not gate.used or tape.position != len(tape.tape):
        raise ValueError('Frozen query construction did not replay completely')
    payload = json.loads(row['wire'][1]['content'])
    allowed = [(r['memory'] if row['baseline'] else r)['id'] for r in payload['evidence']]
    if row['baseline']:
        result['citation_validation'] = citation_diagnostic(result['answer'], allowed)
        result['retrieved_evidence'] = copy.deepcopy(payload['evidence'])
        result['context_policy'] = 'current eligible observations; separately versioned top-k/budgeted readout'
    else:
        result['retrieved_evidence'] = [{'memory': {**r, 'kind': 'observation'}} for r in payload['evidence']]
        # Frozen parser checks the native superset; also validate FINAL supplied IDs.
        invalid = set(result['answer']['evidence_ids']) - set(allowed)
        if invalid:
            result['citation_validation'].update(valid=False, status='rejected')
            result['citation_validation']['errors'].append({'stage': 'final_budget_membership', 'ids': sorted(invalid)})
            result['evaluation_status']['output_status'] = 'processing_failure'
    result.update(readout_version=VERSION, readout_arm=row['arm'], budget_policy=row['policy'],
                  evidence_accounting=copy.deepcopy(row['accounting']), prepared_wire_sha256=row['wire_sha256'])
    # Native diagnostics describe construction before the optional cap.
    result['evidence_accounting']['diagnostic_scope'] = 'native construction plus separately recorded final budget'
    return result, before, method.snapshot()
