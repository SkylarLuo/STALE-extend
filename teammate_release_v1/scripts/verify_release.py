"""Offline release integrity, portable data plans and real runner smoke test."""
import argparse
import ast
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def blocked(*args, **kwargs):
    raise AssertionError('Offline verification forbids networking')


class FakeRetriever:
    def rank(self, *, query_text, candidates, text_getter, top_k):
        return [{'item': c, 'score': 1.0} for c in list(candidates)[:top_k]]


class ScriptedSDK:
    calls = []

    def __init__(self, **kwargs):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    @classmethod
    def create(cls, **kwargs):
        from memory_eval.core import EXTRACTION_PROMPT
        from memory_eval.full_context_baselines import UPDATE_PROMPT
        from memory_eval.evidence_triggered_review import INGEST_PROMPT
        cls.calls.append(copy.deepcopy(kwargs['messages']))
        system, user = [m['content'] for m in kwargs['messages'][:2]]
        payload = json.loads(user)
        if system == EXTRACTION_PROMPT:
            answer = {'observations': [{'text': e['text'], 'evidence_ids': [e['id']],
                'observation_type': 'fact', 'temporal_scope': 'current', 'fact_key': 'project.lead', 'scope': 'project'}
                for e in payload['evidence']]}
        elif system == UPDATE_PROMPT:
            old, new = payload['old_observations'][0], payload['new_observations'][0]
            answer = {'replacements': [{'old_id': old['id'], 'new_id': new['id'], 'effective_time': None,
                        'old_quote': old['text'], 'new_quote': new['text'], 'reason': 'Scripted same-role replacement'}]}
        elif system == INGEST_PROMPT:
            earlier = [e['id'] for e in payload['evidence'] if e['id'] not in {n['id'] for n in payload['new_sources']}]
            answer = {'beliefs': [{'claim': e['text'], 'support_ids': [e['id']]} for e in payload['new_sources']],
                      'reviews': [{'prior_source_ids': earlier, 'reason': 'Scripted potential applicability change'}] if earlier else []}
        else:
            answer = {'answer': 'UNKNOWN', 'support_ids': [], 'evidence_ids': []}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(answer)))],
                               usage=SimpleNamespace(prompt_tokens=7, completion_tokens=3, total_tokens=10))


def smoke():
    from memory_eval import experiment as ex, experiment_spec as schema
    from memory_eval.budgeted_readout import disabled_payload
    ScriptedSDK.calls = []
    runroot = ROOT / 'memory_eval/runs'
    existed = runroot.exists()
    runroot.mkdir(parents=True, exist_ok=True)
    def local(spec, sources):
        return {m: FakeRetriever() for m in {schema.ARM_SOURCE[a] for a in schema.arms_for(spec)}}, {}
    try:
        with tempfile.TemporaryDirectory(prefix='offline_release_', dir=runroot) as name:
            folder = Path(name)
            sample = folder / 'sample.json'
            value = {'uid': 'portable-offline-fixture', 'naive_timezone': 'civil',
                     'timestamps': ['2027-01-01', '2027-01-02'], 'private_gold': 'MUST_NOT_LEAK',
                     'haystack_session': [[{'role': 'user', 'content': 'Project has one lead. Ada is the lead.'}],
                                          [{'role': 'user', 'content': 'Bela is now the lead.'}]],
                     'probing_queries': {f'q{i}': {'text': 'Who leads this project?', 'type': 'QA',
                         'query_time': '2027-01-03', 'history_cutoff': 1} for i in range(7)}}
            sample.write_text(json.dumps(value), encoding='utf-8')
            common = ['--sample', str(sample), '--model', 'OFFLINE_LOCAL_MODEL', '--rpm', '10000000', '--execute']
            with patch('memory_eval.run.read_environment', return_value=('OFFLINE_LOCAL_MODEL', 'fake-key', 'http://offline')), \
                 patch('openai.OpenAI', ScriptedSDK), \
                 patch('cup_mem.llm_layer.client.LLMClient._wait_for_request_slot', return_value=None), \
                 patch.object(ex, 'local_retrievers', side_effect=local), contextlib.redirect_stdout(io.StringIO()):
                out = folder / 'ingest'
                assert ex.main(['ingest', *common, '--policy', 'native_expansion_v1', '--output-dir', str(out), '--request-budget', '5']) == 0
                paths = schema.read(out / 'ingestion_sources.json')
                latest = schema.load_source(schema.LATEST, paths['latest'])
                assert len(latest.snapshot['replacements']) == 1
                stages = [('baselines', ['append', 'latest'], 'source_attachment_cap_v1',
                           ['--source', 'append=' + paths['append'], '--source', 'latest=' + paths['latest']]),
                          ('review', ['review', 'control'], 'native_expansion_v1', ['--source', 'review=' + paths['review']])]
                for stage, methods, policy, sources in stages:
                    target = folder / stage
                    assert ex.main(['run', *common, '--methods', *methods, '--policy', policy,
                                    *sources, '--output-dir', str(target), '--request-budget', '14']) == 0
                    summary = schema.read(target / 'summary.json')
                    assert summary['completed'] and len(summary['queries']) == 14
                    rows = schema.read(target / 'preparation/prepared_queries.json')
                    assert all(r['policy']['name'] == policy for r in rows)
                    if stage == 'review':
                        for i in range(0, 14, 2):
                            left, right = [json.loads(r['wire'][1]['content']) for r in rows[i:i+2]]
                            assert disabled_payload(left) == right
                        snapshots = [schema.read(p) for p in sorted(target.glob('*_before.json'))]
                        assert len(snapshots) == 14 and all(all(b['origin'] == 'ingestion' for b in s['beliefs']) for s in snapshots)
                assert len(ScriptedSDK.calls) == 33  # five ingestion + fourteen + fourteen
                assert 'MUST_NOT_LEAK' not in json.dumps(ScriptedSDK.calls)
                bad = folder / 'wrong_model'
                try:
                    ex.main(['run', '--sample', str(sample), '--model', 'ANOTHER_MODEL', '--methods', 'review',
                             '--source', 'review=' + paths['review'], '--output-dir', str(bad)])
                except ValueError as exc:
                    assert 'model' in str(exc).lower(), str(exc)
                else:
                    raise AssertionError('Different-model checkpoint must be rejected')
    finally:
        if not existed and runroot.exists() and not any(runroot.iterdir()):
            runroot.rmdir()
    return 33


def orchestration_smoke():
    import run_comparison as portable
    runroot = ROOT / 'memory_eval/runs'
    existed = runroot.exists()
    runroot.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix='offline_orchestrator_', dir=runroot) as name:
            folder = Path(name)
            env = folder / 'fake.env'
            env.write_text('PLACEHOLDER=offline', encoding='utf-8')
            for case, ceiling in [('complete', 33), ('failure', 40), ('budget_stop', 18)]:
                output = folder / case
                stages = [dict(name=n, output_dir=str(output / n), logical_answers=q,
                               command=['python', 'scripted-stage', n])
                          for n, q in [('ingestion', 0), ('baselines', 14), ('review_pair', 14)]]
                plan = dict(output_dir=str(output), stages=stages)
                args = SimpleNamespace(env_file=env, model='OFFLINE_LOCAL_MODEL', request_budget=ceiling, rpm=30)
                commands = []
                def scripted(command, **kwargs):
                    commands.append(command)
                    stage = stages[len(commands)-1]
                    target = Path(stage['output_dir'])
                    target.mkdir(parents=True)
                    attempt = 5 if stage['name'] == 'ingestion' else 14
                    passed = case != 'failure'
                    (target / 'usage.json').write_text(json.dumps({'provider_attempts': attempt}), encoding='utf-8')
                    (target / 'summary.json').write_text(json.dumps({'completed': passed}), encoding='utf-8')
                    return SimpleNamespace(returncode=0 if passed else 1)
                with patch('memory_eval.run.read_environment', return_value=('OFFLINE_LOCAL_MODEL', 'fake', 'http://offline')), \
                     patch.object(portable.subprocess, 'run', side_effect=scripted), contextlib.redirect_stdout(io.StringIO()):
                    rc = portable.execute(plan, args)
                state = portable.read(output / 'run_index.json')
                assert rc == (0 if case == 'complete' else 1)
                assert len(commands) == (3 if case == 'complete' else 1)
                assert state['provider_attempts'] == (33 if case == 'complete' else 5)
                if case == 'complete':
                    assert [int(c[c.index('--request-budget')+1]) for c in commands] == [33, 28, 14]
    finally:
        if not existed and runroot.exists() and not any(runroot.iterdir()):
            runroot.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--smoke', action='store_true', help='Also run 33 scripted SDK requests; zero real requests')
    args = parser.parse_args()
    with patch.object(socket.socket, 'connect', blocked), patch.object(socket.socket, 'connect_ex', blocked), \
         patch.object(socket, 'create_connection', blocked), patch.object(socket, 'getaddrinfo', blocked):
        manifest = json.loads((ROOT / 'release_manifest.json').read_text(encoding='utf-8'))
        for name, expected in manifest['files'].items():
            path = ROOT / name
            assert path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected, name
        for path in ROOT.rglob('*.py'):
            ast.parse(path.read_text(encoding='utf-8-sig'), filename=str(path))
        from memory_eval import experiment as ex, experiment_spec as schema
        index = json.loads((ROOT / 'datasets/index.json').read_text(encoding='utf-8'))
        assert len(index['scenarios']) == 50
        conditions = 0
        for case, item in index['scenarios'].items():
            for condition, entry in item['conditions'].items():
                path = ROOT / entry['sample']
                _, parsed = ex.arguments(['run', '--sample', str(path), '--model', 'LOCAL_MODEL_ID'])
                plan, sample, _ = schema.plan(ex.specification(parsed))
                assert len(sample.probes) == 7 and plan['logical_answers'] == 28
                assert 'M_new' not in schema.public_record(sample) and 'expected_value' not in json.dumps(schema.public_record(sample))
                conditions += 1
        assert conditions == 60
        print(f'PASS: {len(manifest["files"])} files match; 50 designs / 60 public inputs load and plan offline.')
        if args.smoke:
            assert smoke() == 33
            print('PASS: 33 scripted SDK requests exercised fresh ingestion, both readout policies, matched review arms, independent snapshots and model mismatch rejection. Real requests: 0.')
            orchestration_smoke()
            print('PASS: portable launcher shares the attempt budget, stops after failure, and stops before an unaffordable stage.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
