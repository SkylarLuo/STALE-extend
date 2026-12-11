"""Generic memory experiment v1: bundled sample -> ingestion -> independent probes.

run/ingest/probe are read-only plans unless --execute is explicitly supplied.
prepare uses only local retrieval with network blocked. No scenario registry.
"""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import socket
import threading
from types import SimpleNamespace
from unittest.mock import patch

from . import experiment_spec as schema
from .budgeted_readout import (Policy, NATIVE, CAPPED, RANKING, REVIEW, CONTROL,
                              prepare, execute_prepared, disabled_payload, digest, input_bytes)
from .data import Probe
from .probe_saved_memory import read, sha, load_source
from .runner import Journal


@contextmanager
def offline_network():
    def blocked(*args, **kwargs):
        raise AssertionError('Network disabled during local experiment preparation')
    with patch.object(socket.socket, 'connect', blocked), patch.object(socket.socket, 'connect_ex', blocked), \
         patch.object(socket, 'create_connection', blocked), patch.object(socket, 'getaddrinfo', blocked):
        yield


def progress(message):
    print(message, flush=True)


class ProgressJournal(Journal):
    """Preserve full runtime logs on disk; print only safe progress fields."""
    def __init__(self, directory, redact=lambda value: value):
        super().__init__(directory, redact)
        self.events = []

    def emit(self, event):
        self.events.append(event)
        super().emit(event)
        if event.get('event') in ('llm_request', 'llm_response', 'llm_error'):
            fields = ('event', 'method', 'query_label', 'session_index', 'attempt', 'status_code', 'scheduled_backoff_seconds')
            progress(json.dumps({k: event[k] for k in fields if k in event}))


def local_retrievers(spec, sources):
    from cup_mem.retrieval.embedding import build_retriever
    paths = {s.method: s.manifest['embedding_path'] for s in sources}
    if not sources:
        paths = {m: spec['embedding_path'] for m in {schema.ARM_SOURCE[a] for a in schema.arms_for(spec)}}
    loaded, hashes, result = {}, {}, {}
    with offline_network():
        for method, path in paths.items():
            path = Path(path).resolve()
            if str(path) not in loaded:
                files = [p for p in sorted(path.rglob('*')) if p.is_file()]
                if not files:
                    raise ValueError('Local embedding assets are missing')
                hashes.update({str(p): sha(p) for p in files})
                loaded[str(path)] = build_retriever(str(path), device='cpu')
            result[method] = loaded[str(path)]
    return result, hashes


def prepare_rows(plan, sample, sources, retrievers):
    selected = plan['arms']
    by_pair = {}
    for source in sources:
        for probe in schema.probes_for(source, sample):
            for row in prepare(source, probe, retrievers[source.method], Policy(**plan['policy'])):
                if row['arm'] in selected:
                    by_pair[(probe.label, row['arm'])] = row
    rows = [by_pair[(label, arm)] for label in plan['probes'] for arm in selected]
    for label in plan['probes']:
        pair = {r['arm']: r for r in rows if r['probe']['label'] == label}
        if REVIEW in pair and CONTROL in pair:
            left, right = [json.loads(pair[a]['wire'][1]['content']) for a in (REVIEW, CONTROL)]
            if disabled_payload(left) != right:
                raise ValueError('Review/control differ beyond annotations')
    return rows


def write_prepared(directory, plan, sample, rows, hashes):
    journal = Journal(directory)
    journal.save('public_sample.json', schema.public_record(sample))
    journal.save('prepared_queries.json', rows)
    journal.save('assessment_template.json', schema.assessment_rows(rows, schema.annotation_ids(plan['spec'], sample)))
    manifest = {**plan, 'mode': 'offline_prepared', 'embedding_asset_hashes': hashes,
                'prepared_queries_sha256': sha(Path(directory) / 'prepared_queries.json')}
    journal.save('manifest.json', manifest)
    return manifest


def validate_prepared(directory):
    directory = Path(directory).resolve()
    manifest = read(directory / 'manifest.json')
    if manifest.get('protocol') != schema.VERSION or manifest.get('mode') != 'offline_prepared':
        raise ValueError('Expected a generic_memory_experiment_v1 preparation')
    current, sample, sources = schema.plan(manifest['spec'], require_sources=True)
    for key in ('uid', 'arms', 'probes', 'policy', 'logical_answers', 'input_hashes', 'code_hashes',
                'source_provenance', 'timezone_policies'):
        if current[key] != manifest[key]:
            raise ValueError('Prepared provenance differs: ' + key)
    if sha(directory / 'prepared_queries.json') != manifest['prepared_queries_sha256']:
        raise ValueError('Prepared query file changed; create a new preparation')
    for path, expected in manifest['embedding_asset_hashes'].items():
        if sha(path) != expected:
            raise ValueError('Embedding asset changed')
    rows = read(directory / 'prepared_queries.json')
    expected = {(label, arm) for label in current['probes'] for arm in current['arms']}
    if len(rows) != len(expected) or {(r['probe']['label'], r['arm']) for r in rows} != expected:
        raise ValueError('Missing/duplicate/unknown prepared query')
    source_lookup = {s.method: s for s in sources}
    for row in rows:
        source = source_lookup[schema.ARM_SOURCE[row['arm']]]
        probes = {p.label: p for p in schema.probes_for(source, sample)}
        if (row['policy'] != current['policy'] or row['source_method'] != source.method
                or row['probe'] != asdict(probes[row['probe']['label']]) or row['wire_sha256'] != digest(row['wire'])):
            raise ValueError('Prepared row differs from declared sample/readout')
    for label in current['probes']:
        pair = {r['arm']: r for r in rows if r['probe']['label'] == label}
        if REVIEW in pair and CONTROL in pair:
            if disabled_payload(json.loads(pair[REVIEW]['wire'][1]['content'])) != json.loads(pair[CONTROL]['wire'][1]['content']):
                raise ValueError('Prepared flag pair is not matched')
    return manifest, sample, sources, rows


def guarded_factory(factory, policy, context):
    from .runtime import BudgetExceeded
    def construct(**credentials):
        sdk = factory(**credentials)
        def create(**kwargs):
            if (context.get('phase') == 'probe' and policy.name == CAPPED
                    and input_bytes(kwargs.get('messages', [])) > policy.max_input_bytes):
                raise BudgetExceeded('Provider input/JSON repair exceeds readout byte cap')
            return sdk.chat.completions.create(**kwargs)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return construct


def transport(spec, output, rpm, request_budget, env_file):
    from .run import read_environment
    from .runtime import ContextClient, Quota, redactor, instrumented_factory
    model, key, url = read_environment(env_file)
    if model != spec['model']:
        raise ValueError('Configured model differs from plan/checkpoints')
    from openai import OpenAI
    from cup_mem.llm_layer.client import LLMClient
    quota, context, local = Quota(rpm=rpm, request_budget=request_budget), {}, threading.local()
    journal = ProgressJournal(output, redactor([key, url]))
    factory = guarded_factory(instrumented_factory(OpenAI, quota, journal, context, local), schema.policy_for(spec), context)
    llm = ContextClient(LLMClient(model=model, api_key=key, base_url=url.rstrip('/'), cache_dir=None, openai_cls=factory), local)
    return llm, quota, journal, context


def ingest(sample, spec, output, llm, quota, retrievers, context):
    """Current ingestion only; one review construction supplies both flag arms."""
    from .core import ObservationExtractor
    from .full_context_baselines import FullContextMethod, provenance as baseline_policy
    from .evidence_triggered_review import EvidenceTriggeredReview, provenance as review_policy
    from .runtime import BudgetExceeded
    directory = Path(output) / 'ingestion'
    run_journal, checkpoint = Journal(directory), Journal(directory / 'sample_0')
    run_journal.save('manifest.json', {'protocol': schema.VERSION, 'model': spec['model'],
        'top_k_observation_baselines': spec['top_k'], 'embedding_path': spec['embedding_path'],
        'full_context_policy': baseline_policy(), 'evidence_triggered_review_policy': review_policy(),
        'generic_runner_hashes': schema.code_hashes(), 'probe_execution': 'disabled during ingestion'})
    checkpoint.save('public_inputs.json', {'uid': sample.uid, 'naive_timezone': sample.naive_timezone,
        'sessions': [asdict(s) for s in sample.sessions], 'probes': [asdict(p) for p in sample.probes]})
    needed = {schema.ARM_SOURCE[a] for a in schema.arms_for(spec)}
    extractor = ObservationExtractor(llm)
    extractor.naive_timezone = sample.naive_timezone
    methods = [FullContextMethod(m, extractor, llm) for m in (schema.APPEND, schema.LATEST) if m in needed]
    if REVIEW in needed:
        methods.append(EvidenceTriggeredReview(llm, retrievers[REVIEW], spec['top_k'], True))
    summary = {'uid': sample.uid, 'selected_session_indices': [s.index for s in sample.sessions],
               'methods': {}, 'completed': False}
    for method in methods:
        summary['methods'][method.name] = {'ingestion_completed': False, 'ingested_sessions': [],
            'last_completed_session': None, 'completed': False, 'queries': []}
    checkpoint.save('summary.json', summary)
    for method in methods:
        method.naive_timezone = sample.naive_timezone
        state = summary['methods'][method.name]
        for session in sample.sessions:
            context.clear()
            context.update(phase='ingestion', method=method.name, stage='session', session_index=session.index)
            progress(f'Ingesting {method.name}: session {session.index + 1}/{len(sample.sessions)}')
            checkpoint.save(f'{method.name}_s{session.index}_before.json', method.snapshot())
            try:
                if quota.attempts >= quota.request_budget:
                    raise BudgetExceeded('Invocation budget exhausted during ingestion')
                trace = method.ingest(session)
                checkpoint.save(f'{method.name}_s{session.index}_after.json', method.snapshot())
                checkpoint.emit({'event': 'session', 'method': method.name, 'session_index': session.index, 'trace': trace})
                # The adapter's fallback remains in the after-state for diagnosis.
                # This harness stops further spending on swallowed provider errors.
                if any(e.get('kind') == 'provider' for e in trace.get('errors', [])):
                    raise RuntimeError('Ingestion provider failure retained in checkpoint; stopping')
            except Exception as exc:
                state['failure'] = {'error_type': type(exc).__name__, 'status_code': getattr(exc, 'status_code', None),
                                    'session_index': session.index}
                checkpoint.save('summary.json', summary)
                raise
            state['ingested_sessions'].append(session.index)
            state['last_completed_session'] = session.index
            checkpoint.save('summary.json', summary)
        state.update(ingestion_completed=True, completed=True)
        checkpoint.save('summary.json', summary)
    summary.update(completed=True, finished=True)
    checkpoint.save('summary.json', summary)
    return {key: str(directory) for key, method in schema.SOURCE_METHODS.items() if method in needed}


def query_loop(plan, sample, sources, rows, llm, quota, journal, context):
    from .runtime import BudgetExceeded
    lookup = {s.method: s for s in sources}
    assessment = schema.assessment_rows(rows, schema.annotation_ids(plan['spec'], sample))
    summary = {'protocol': schema.VERSION, 'uid': sample.uid, 'completed': False,
               'queries': [], 'failures': [], 'planned_queries': len(rows)}
    journal.save('summary.json', summary)
    journal.save('assessment_template.json', assessment)
    for number, row in enumerate(rows):
        context.clear()
        context.update(phase='probe', stage='query', method=row['arm'], query_label=row['probe']['label'])
        progress(f"Question {number + 1}/{len(rows)}: {row['arm']} / {row['probe']['label']}")
        start = len(journal.events)
        try:
            if quota.attempts >= quota.request_budget:
                raise BudgetExceeded('Invocation budget exhausted before next probe')
            result, before, after = execute_prepared(lookup[row['source_method']], row, llm)
            stem = f"{row['arm']}_q{number:03d}"
            journal.save(stem + '_before.json', before)
            journal.save(stem + '_after.json', after)
            events = journal.events[start:]
            responses = [e for e in events if e['event'] == 'llm_response']
            accounting = result['evidence_accounting']
            accounting['actual_provider_requests'] = [{'attempt': e['attempt'], 'input_message_bytes': input_bytes(e['messages']),
                'messages_sha256': digest(e['messages'])} for e in events if e['event'] == 'llm_request']
            accounting['provider_prompt_tokens_by_response'] = [
                {'attempt': e['attempt'], 'prompt_tokens': e['usage'].get('prompt_tokens')} for e in responses]
            accounting['provider_input_tokens'] = responses[-1]['usage'].get('prompt_tokens') if responses else None
            accounting['total_known_provider_input_tokens'] = sum(e['usage'].get('prompt_tokens') or 0 for e in responses)
            accounting['failed_attempt_tokens'] = 'unknown unless reported; never imputed as zero'
            summary['queries'].append(result)
            journal.emit({'event': 'query', **context, **result})
            failure = result.get('evaluation_status', {}).get('output_status') == 'processing_failure'
            assessment[number]['response_status'] = 'processing_failure' if failure else 'returned'
            if failure:
                raise RuntimeError('Adapter processing failure; stopping after preserving output')
        except Exception as exc:
            summary['failures'].append({**context, 'error_type': type(exc).__name__, 'status_code': getattr(exc, 'status_code', None)})
            if assessment[number]['response_status'] == 'not_executed':
                assessment[number]['response_status'] = 'provider_failure' if getattr(exc, 'status_code', None) else 'processing_failure'
            journal.emit({'event': 'error', **summary['failures'][-1]})
            progress('Stopped on failure; see summary.json and events.jsonl. No automatic rerun.')
            break
        finally:
            journal.save('assessment_template.json', assessment)
            journal.save('summary.json', summary)
    summary.update(completed=len(summary['queries']) == len(rows) and not summary['failures'], finished=True)
    journal.save('summary.json', summary)
    return summary


def live(plan, sample, sources, output, args, prepared=None):
    # Local asset loading/validation happens before credentials or any provider call.
    if prepared is None:
        retrievers, hashes = local_retrievers(plan['spec'], sources)
    else:
        retrievers, hashes = {}, prepared['manifest']['embedding_asset_hashes']
    llm, quota, journal, context = transport(plan['spec'], output, args.rpm, args.request_budget, args.env_file)
    journal.save('manifest.json', {**plan, 'mode': 'explicit_live', 'command': args.command,
        'request_budget': args.request_budget, 'rpm': args.rpm, 'response_cache': 'disabled'})
    journal.save('public_sample.json', schema.public_record(sample))
    result = None
    try:
        if not sources:
            paths = ingest(sample, plan['spec'], output, llm, quota, retrievers, context)
            spec = {**plan['spec'], 'sources': paths}
            journal.save('ingestion_sources.json', paths)
            if args.command != 'ingest':
                plan, sample, sources = schema.plan(spec, require_sources=True)
        if args.command == 'ingest':
            result = {'protocol': schema.VERSION, 'uid': sample.uid, 'completed': True, 'phase': 'ingestion', 'queries': []}
            journal.save('summary.json', result)
        else:
            if prepared is None:
                rows = prepare_rows(plan, sample, sources, retrievers)
                write_prepared(Path(output) / 'preparation', plan, sample, rows, hashes)
            else:
                rows = prepared['rows']
                journal.save('prepared_queries.json', rows)
                journal.save('preparation_reference.json', prepared['reference'])
            result = query_loop(plan, sample, sources, rows, llm, quota, journal, context)
    except Exception as exc:
        result = {'protocol': schema.VERSION, 'uid': sample.uid, 'completed': False,
                  'failure': {**context, 'error_type': type(exc).__name__, 'status_code': getattr(exc, 'status_code', None)}}
        journal.save('summary.json', result)
        progress('Stopped; preserved partial output. See summary.json and events.jsonl.')
    finally:
        journal.save('usage.json', {'provider_attempts': quota.attempts, 'quota_scope': 'shared invocation only',
            'logical_calls': llm.get_call_records(), 'native_client_summary': llm.get_usage_summary()})
    progress(f"Results: {output}; completed={result['completed']}; provider attempts={quota.attempts}")
    return 0 if result['completed'] else 1


def show_status(directory):
    directory = Path(directory).resolve()
    if not directory.is_dir():
        raise ValueError('Run directory does not exist')
    events = []
    path = directory / 'events.jsonl'
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass  # An active writer may not have finished the last line.
    summary = read(directory / 'summary.json') if (directory / 'summary.json').exists() else {}
    latest = events[-1] if events else {}
    value = {'directory': str(directory), 'completed': summary.get('completed'),
        'completed_queries': len(summary.get('queries', [])),
        'recorded_provider_requests': sum(e.get('event') == 'llm_request' for e in events),
        'recorded_responses': sum(e.get('event') == 'llm_response' for e in events),
        'recorded_provider_errors': sum(e.get('event') == 'llm_error' for e in events),
        'latest': {k: latest[k] for k in ('timestamp', 'event', 'method', 'query_label', 'attempt',
                                        'status_code', 'scheduled_backoff_seconds') if k in latest},
        'note': 'Log snapshot; absence of new events does not prove a process is running'}
    progress(json.dumps(value, indent=2))
    return value


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('run', 'ingest', 'prepare', 'probe', 'status'))
    parser.add_argument('--config')
    parser.add_argument('--sample')
    parser.add_argument('--sample-index', type=int)
    parser.add_argument('--sample-uid')
    parser.add_argument('--source', action='append', metavar='append|latest|review=RUN')
    parser.add_argument('--sample-dir')
    parser.add_argument('--methods', nargs='+', choices=list(schema.ALIASES))
    parser.add_argument('--policy', choices=(NATIVE, CAPPED))
    parser.add_argument('--top-k', type=int)
    parser.add_argument('--ranking', choices=RANKING)
    parser.add_argument('--source-cap', type=int)
    parser.add_argument('--max-input-bytes', type=int)
    parser.add_argument('--model')
    parser.add_argument('--embedding-path')
    parser.add_argument('--naive-timezone', choices=('UTC', 'civil'))
    parser.add_argument('--allow-mixed-timezones', action='store_true', default=None)
    parser.add_argument('--annotations')
    parser.add_argument('--prepared-dir')
    parser.add_argument('--run-dir')
    parser.add_argument('--output-dir')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--rpm', type=int)
    parser.add_argument('--request-budget', type=int)
    parser.add_argument('--env-file', default=str(schema.REPO / 'STALE/.env'))
    return parser, parser.parse_args(argv)


def specification(args):
    spec = {'sample_dir': 'sample_0', 'methods': list(schema.ALIASES), 'policy': CAPPED, 'top_k': 8,
            'ranking': RANKING[0], 'source_cap': 8, 'max_input_bytes': 24000, 'model': 'gemini-3.1-flash-lite',
            'embedding_path': str(schema.REPO / 'cup_mem/models/all-MiniLM-L6-v2'), 'sources': {},
            'allow_mixed_timezones': False}
    if args.config:
        spec.update(schema.load_config(args.config))
    for key in schema.CONFIG_KEYS - {'sources'}:
        value = getattr(args, key, None)
        if value is not None:
            spec[key] = str(Path(value).resolve()) if key in schema.PATH_KEYS else value
    if args.source:
        sources = {}
        for value in args.source:
            if '=' not in value:
                raise ValueError('--source needs append|latest|review=RUN')
            key, path = value.split('=', 1)
            if key in sources:
                raise ValueError('Duplicate ingestion source')
            sources[key] = str(Path(path).resolve())
        spec['sources'] = sources
    if not spec.get('sample'):
        raise ValueError('Provide --sample or a config naming a bundled sample')
    return spec


def main(argv=None):
    parser, args = arguments(argv)
    if args.command == 'status':
        if not args.run_dir or args.execute:
            parser.error('status requires --run-dir and is read-only')
        show_status(args.run_dir)
        return 0
    prepared = None
    if args.command == 'probe':
        if not args.prepared_dir:
            parser.error('probe requires --prepared-dir')
        if any(getattr(args, k) is not None for k in schema.CONFIG_KEYS if hasattr(args, k)) or args.config or args.source:
            parser.error('probe uses the reviewed preparation; do not override sample/method/budget options')
        manifest, sample, sources, rows = validate_prepared(args.prepared_dir)
        plan = {k: v for k, v in manifest.items() if k not in ('mode', 'embedding_asset_hashes', 'prepared_queries_sha256')}
        prepared = {'manifest': manifest, 'rows': rows, 'reference': {
            'directory': str(Path(args.prepared_dir).resolve()), 'manifest_sha256': sha(Path(args.prepared_dir) / 'manifest.json')}}
    else:
        if args.prepared_dir:
            parser.error('--prepared-dir belongs to the probe command')
        spec = specification(args)
        if args.command == 'ingest' and spec.get('sources'):
            parser.error('ingest creates fresh checkpoints; use run/prepare to reuse existing checkpoints')
        plan, sample, sources = schema.plan(spec, require_sources=args.command == 'prepare', require_probes=args.command != 'ingest')
    progress(json.dumps({k: plan[k] for k in ('protocol', 'uid', 'session_count', 'arms', 'probes', 'policy',
                                            'logical_answers', 'reuse_ingestion', 'ingestion_calls', 'quota_scope')}, indent=2))
    if args.command == 'prepare':
        if args.execute or not args.output_dir:
            parser.error('prepare is offline and requires a NEW --output-dir; omit --execute')
        output = schema.new_output(args.output_dir)
        retrievers, hashes = local_retrievers(plan['spec'], sources)
        with offline_network():
            rows = prepare_rows(plan, sample, sources, retrievers)
        write_prepared(output, plan, sample, rows, hashes)
        progress(f'Prepared {len(rows)} exact inputs offline: {output}; provider attempts=0')
        return 0
    if not args.execute:
        progress('Plan only. No model calls, credentials, embeddings or output directory accessed.')
        return 0
    if not args.output_dir or not args.rpm or not args.request_budget or args.rpm <= 0 or not 1 <= args.request_budget <= 500:
        parser.error('--execute requires NEW --output-dir, positive --rpm, --request-budget between 1 and 500')
    return live(plan, sample, sources, schema.new_output(args.output_dir), args, prepared)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        # Provider exception bodies may contain endpoint credentials.
        progress('Cannot run experiment: ' + type(exc).__name__ + (': ' + str(exc) if isinstance(exc, (ValueError, FileNotFoundError)) else '. See saved diagnostics.'))
        raise SystemExit(1) from None
