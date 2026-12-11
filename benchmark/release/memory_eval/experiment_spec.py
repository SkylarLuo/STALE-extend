"""Scenario-independent public samples, configuration and saved-source validation.

Private annotations never become model input. Existing public_sample() and
saved-state loaders own time handling, adapter compatibility and restoration.
"""
from dataclasses import asdict, replace
from pathlib import Path

from .budgeted_readout import Policy, ARMS, TOPK_APPEND, TOPK_LATEST, REVIEW, CONTROL
from .data import public_sample, validate_sample
from .full_context_baselines import APPEND, LATEST
from .probe_saved_memory import ROOT, REPO, load_source, load_probes, read, sha

VERSION = 'generic_memory_experiment_v1'
ALIASES = {'append': TOPK_APPEND, 'latest': TOPK_LATEST, 'review': REVIEW, 'control': CONTROL}
SOURCE_METHODS = {'append': APPEND, 'latest': LATEST, 'review': REVIEW}
ARM_SOURCE = {TOPK_APPEND: APPEND, TOPK_LATEST: LATEST, REVIEW: REVIEW, CONTROL: REVIEW}
CONFIG_KEYS = {'sample', 'sample_index', 'sample_uid', 'sources', 'sample_dir', 'methods',
               'policy', 'top_k', 'ranking', 'source_cap', 'max_input_bytes', 'model',
               'embedding_path', 'naive_timezone', 'allow_mixed_timezones', 'annotations'}
PATH_KEYS = {'sample', 'annotations', 'embedding_path'}


def load_config(path):
    path = Path(path).resolve()
    value = read(path)
    if not isinstance(value, dict) or set(value) - CONFIG_KEYS:
        raise ValueError('Unknown configuration field; credentials/output paths do not belong in config')
    result = dict(value)
    for key in PATH_KEYS:
        if result.get(key):
            result[key] = str((path.parent / result[key]).resolve())
    if 'sources' in result:
        if not isinstance(result['sources'], dict) or set(result['sources']) - SOURCE_METHODS.keys():
            raise ValueError('sources must map append/latest/review to saved run paths')
        result['sources'] = {k: str((path.parent / v).resolve()) for k, v in result['sources'].items()}
    return result


def sample_from_spec(spec):
    raw = read(spec['sample'])
    records = raw if isinstance(raw, list) else raw.get('data', [raw]) if isinstance(raw, dict) else None
    if not isinstance(records, list) or not records or any(not isinstance(r, dict) for r in records):
        raise ValueError('Expected one sample, a sample list, or {data: [...]}')
    index, uid = spec.get('sample_index'), spec.get('sample_uid')
    if index is not None and uid is not None:
        raise ValueError('Choose sample-index OR sample-uid')
    if uid is not None:
        matches = [r for r in records if r.get('uid') == uid]
    elif index is not None:
        if type(index) is not int or not 0 <= index < len(records):
            raise ValueError('Sample index outside dataset')
        matches = [records[index]]
    else:
        matches = records
    if len(matches) != 1:
        raise ValueError('Select exactly one sample by --sample-index or --sample-uid')
    record = matches[0]
    zone = spec.get('naive_timezone')
    if zone is None:
        zone = record.get('naive_timezone')
    zone = None if zone == 'civil' else zone
    sample = public_sample(record, zone)
    validate_sample(sample)
    if not sample.uid or any(not p.label or not p.text.strip() or not p.type for p in sample.probes):
        raise ValueError('Sample/probe identity and question text must be nonempty')
    return sample


def public_record(sample):
    """Single self-contained PUBLIC sample; storage format already supported by data.py."""
    return {'uid': sample.uid, 'naive_timezone': sample.naive_timezone,
            'timestamps': [s.timestamp for s in sample.sessions],
            'haystack_session': [list(s.messages) for s in sample.sessions],
            'probing_queries': {p.label: {k: v for k, v in asdict(p).items() if k != 'label'} for p in sample.probes}}


def arms_for(spec):
    methods = spec.get('methods', list(ALIASES))
    if not isinstance(methods, list) or not methods or len(set(methods)) != len(methods) or set(methods) - ALIASES.keys():
        raise ValueError('Choose distinct methods from append/latest/review/control')
    return [ALIASES[m] for m in methods]


def policy_for(spec):
    return Policy(spec['policy'], spec['top_k'], spec['ranking'], spec['source_cap'], spec['max_input_bytes'])


def annotation_ids(spec, sample):
    if not spec.get('annotations'):
        return None
    value = read(spec['annotations'])
    if (not isinstance(value, dict) or set(value) - {'version', 'uid', 'necessary_source_ids'}
            or value.get('uid') != sample.uid or not isinstance(value.get('version'), str)
            or not isinstance(value.get('necessary_source_ids'), dict)):
        raise ValueError('Assessment sidecar must contain version, matching uid and necessary_source_ids')
    known = {e['id'] for s in sample.sessions for e in s.evidence()}
    labels = {p.label for p in sample.probes}
    for label, ids in value['necessary_source_ids'].items():
        if (label not in labels or not isinstance(ids, list) or not ids or any(not isinstance(i, str) or i not in known for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('Assessment sidecar names unknown/duplicate/empty sources or probe labels')
    return value['necessary_source_ids']


def probes_for(source, sample):
    # Preserve checkpoint interpretation; never mutate a saved public_inputs file.
    rows = [asdict(replace(p, naive_timezone=source.public.get('naive_timezone'))) for p in sample.probes]
    view = replace(source, public={**source.public, 'probes': rows})
    return load_probes(view)


def sources_for(spec, sample, require=False):
    paths = spec.get('sources', {})
    needed = {ARM_SOURCE[a] for a in arms_for(spec)}
    if not paths:
        if require:
            raise ValueError('Offline preparation requires completed --source checkpoints; use ingest/run for new data')
        return []
    if not isinstance(paths, dict) or set(paths) - SOURCE_METHODS.keys():
        raise ValueError('Only append/latest/review ingestion sources are accepted; control shares review')
    selected = {SOURCE_METHODS[k]: v for k, v in paths.items() if SOURCE_METHODS[k] in needed}
    if set(selected) != needed:
        raise ValueError('Supply the ingestion sources required by selected methods')
    sources = [load_source(m, path, spec.get('sample_dir', 'sample_0')) for m, path in selected.items()]
    zones = set()
    for source in sources:
        zone = source.public.get('naive_timezone')
        zones.add(zone)
        if source.public['uid'] != sample.uid or source.sessions != list(sample.sessions):
            raise ValueError('Saved source must match selected sample UID and ALL public sessions exactly')
        if source.manifest['model'] != spec['model']:
            raise ValueError('Saved source model differs from --model')
        if zone != sample.naive_timezone and not spec.get('allow_mixed_timezones'):
            raise ValueError('Saved timezone differs; use explicit --allow-mixed-timezones for a documented legacy comparison')
        probes_for(source, sample)
    if len(zones) > 1 and not spec.get('allow_mixed_timezones'):
        raise ValueError('Mixed checkpoint timezone policies require explicit acknowledgment')
    return sources


def code_hashes():
    names = ('experiment.py', 'experiment_spec.py', 'budgeted_readout.py', 'core.py', 'data.py',
             'full_context_baselines.py', 'evidence_triggered_review.py', 'selective_refresh.py',
             'probe_saved_memory.py', 'runtime.py', 'runner.py', 'run.py', 'slots.py')
    paths = [ROOT / n for n in names]
    paths += [REPO / 'cup_mem/retrieval/embedding.py', REPO / 'cup_mem/llm_layer/client.py']
    return {str(p): sha(p) for p in paths}


def plan(spec, require_sources=False, require_probes=True):
    if not isinstance(spec.get('model'), str) or not spec['model'].strip():
        raise ValueError('Model must be a nonempty pinned name')
    sample = sample_from_spec(spec)
    policy_for(spec)
    arms = arms_for(spec)
    if require_probes and not sample.probes:
        raise ValueError('Embed probing_queries in the sample; no separate probe file is required')
    if any(p.history_cutoff != len(sample.sessions) - 1 for p in sample.probes):
        raise ValueError('This protocol probes final ingestion; every history_cutoff must name the final session')
    annotations = annotation_ids(spec, sample)
    sources = sources_for(spec, sample, require_sources)
    inputs = {spec['sample']: sha(spec['sample'])}
    if spec.get('annotations'):
        inputs[spec['annotations']] = sha(spec['annotations'])
    value = {'protocol': VERSION, 'spec': spec, 'uid': sample.uid, 'session_count': len(sample.sessions),
             'arms': arms, 'probes': [p.label for p in sample.probes], 'policy': asdict(policy_for(spec)),
             'logical_answers': len(arms) * len(sample.probes), 'reuse_ingestion': bool(sources),
             'ingestion_calls': 0 if sources else 'data-dependent: shared observation extraction, direct replacement, review ingestion',
             'judge_calls': 0, 'embedding_api_calls': 0, 'input_hashes': inputs, 'code_hashes': code_hashes(),
             'source_provenance': [s.provenance for s in sources],
             'timezone_policies': {s.method: s.public.get('naive_timezone') for s in sources},
             'assessment_coverage': 'sidecar, never model input' if annotations is not None else 'not annotated; left null',
             'quota_scope': 'shared invocation cap, including ingestion/repair/failed attempts; not an account/day counter'}
    return value, sample, sources


def new_output(path):
    path = Path(path).resolve()
    if ROOT not in path.parents or path.exists() or path in (ROOT / 'runs', ROOT / 'protocols'):
        raise ValueError('Output must be a NEW subdirectory inside memory_eval')
    forbidden = [ROOT / n for n in ('datasets', 'datasets_from_gemini', 'versions', 'experiments', 'finalization')]
    if any(path == p or p in path.parents for p in forbidden):
        raise ValueError('Keep output outside preserved inputs/code bundles')
    for parent in path.parents:
        if parent == ROOT:
            break
        if (parent / 'manifest.json').exists():
            raise ValueError('Keep output outside existing run/preparation manifests')
    return path


def assessment_rows(rows, annotations):
    output = []
    for row in rows:
        label = row['probe']['label']
        necessary = (annotations or {}).get(label)
        available = set(row['accounting']['source_ids'])
        coverage = None if necessary is None else {'necessary_source_ids': necessary,
            'covered_source_ids': sorted(set(necessary) & available), 'missing_source_ids': sorted(set(necessary) - available),
            'covered': len(set(necessary) & available), 'required': len(necessary), 'complete': set(necessary) <= available}
        output.append({'arm': row['arm'], 'probe': label, 'response_status': 'not_executed',
            'probe_type': row['probe']['type'],
            'necessary_source_coverage': coverage, 'state_recognition': None, 'premise_rejection': None,
            'corrected_draft': None, 'stale_action': None, 'abstention': None, 'historical_retention': None,
            'unsupported_action_claim': None, 'mixed_stale_and_correct': None, 'reviewer_notes': ''})
    return output
