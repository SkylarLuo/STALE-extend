"""Portable orchestrator for the CURRENT readout settings. Plan by default."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def choose_sample(scenario, condition):
    index = read(ROOT / 'datasets/index.json')
    if scenario not in index['scenarios']:
        raise ValueError('Unknown scenario; use --list')
    item = index['scenarios'][scenario]
    if condition not in item['conditions']:
        raise ValueError('This condition is not prepared for this scenario; use --list')
    return ROOT / item['conditions'][condition]['sample']


def build_plan(args):
    if not args.scenario or not args.model:
        raise ValueError('--scenario and --model are required unless using --list')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', args.run_id):
        raise ValueError('Use a simple unique run-id without directory separators')
    if args.request_budget <= 0 or args.rpm <= 0:
        raise ValueError('Request budget and RPM must be positive')
    sample = choose_sample(args.scenario, args.condition)
    output = ROOT / 'memory_eval/runs/teammate_v1' / args.run_id
    common = ['--sample', str(sample), '--model', args.model, '--top-k', '8',
              '--ranking', 'legacy_temporal_priority_v1', '--embedding-path', str(args.embedding_path.resolve())]
    ingest = output / 'ingestion_stage'
    saved = ingest / 'ingestion'
    stages = [
        ('ingestion', 'ingest', common + ['--methods', 'append', 'latest', 'review', 'control',
                                        '--policy', 'native_expansion_v1'], ingest, 0),
        ('baselines', 'run', common + ['--methods', 'append', 'latest', '--policy', 'source_attachment_cap_v1',
                                      '--source-cap', '8', '--max-input-bytes', '24000',
                                      '--source', 'append=' + str(saved), '--source', 'latest=' + str(saved)],
         output / 'baseline_stage', 14),
        ('review_pair', 'run', common + ['--methods', 'review', 'control', '--policy', 'native_expansion_v1',
                                        '--source', 'review=' + str(saved)], output / 'review_stage', 14)
    ]
    return dict(protocol='teammate_current_comparison_v1', model=args.model,
                scenario=args.scenario, condition=args.condition, sample=str(sample), output_dir=str(output),
                request_budget=args.request_budget, expected_query_answers=28, ingestion_calls='data-dependent',
                query_independence='restore original ingestion before every question',
                policy_note='Baselines cap8/24000 bytes; review pair native support expansion; current semantics unchanged',
                new_judge_calls=0, stages=[dict(name=n, output_dir=str(o), logical_answers=q,
                    command=[sys.executable, '-B', '-m', 'memory_eval.experiment', c, *v, '--output-dir', str(o)])
                    for n, c, v, o, q in stages])


def execute(plan, args):
    output = Path(plan['output_dir'])
    if output.exists():
        raise ValueError('Run already exists; preserved. Choose another run-id only for a deliberate new trial.')
    if not args.env_file.is_file():
        raise ValueError('Configure .env first; no request has been made')
    from memory_eval.run import read_environment
    if read_environment(args.env_file)[0] != args.model:
        raise ValueError('--model and TARGET_MODEL must agree')
    output.mkdir(parents=True)
    state = {**plan, 'completed': False, 'provider_attempts': 0, 'executed_stages': []}
    def save():
        (output / 'run_index.json').write_text(json.dumps(state, indent=2) + '\n', encoding='utf-8')
    save()
    for stage in plan['stages']:
        remaining = args.request_budget - state['provider_attempts']
        if remaining < max(1, stage['logical_answers']):
            state['stop_reason'] = 'Insufficient remaining invocation allowance for next stage'
            save()
            return 1
        command = stage['command'] + ['--execute', '--rpm', str(args.rpm), '--request-budget', str(min(remaining, 500)),
                                      '--env-file', str(args.env_file.resolve())]
        print('Starting ' + stage['name'] + '; remaining attempt allowance=' + str(remaining), flush=True)
        result = subprocess.run(command, cwd=ROOT, check=False)
        usage = Path(stage['output_dir']) / 'usage.json'
        attempts = read(usage)['provider_attempts'] if usage.exists() else None
        summary_path = Path(stage['output_dir']) / 'summary.json'
        complete = summary_path.exists() and read(summary_path).get('completed') is True
        state['executed_stages'].append(dict(name=stage['name'], output_dir=stage['output_dir'],
                                             returncode=result.returncode, provider_attempts=attempts, completed=complete))
        if attempts is not None:
            state['provider_attempts'] += attempts
        if result.returncode or not complete or attempts is None:
            state['stop_reason'] = 'Stage failed or accounting incomplete; partial results preserved; no automatic rerun'
            save()
            return 1
        save()
    state['completed'] = True
    save()
    print('Completed: ' + str(output), flush=True)
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--list', action='store_true')
    p.add_argument('--scenario')
    p.add_argument('--condition', choices=['d00', 'd10'], default='d00')
    p.add_argument('--model')
    p.add_argument('--run-id', default='preview_001')
    p.add_argument('--execute', action='store_true')
    p.add_argument('--request-budget', type=int, default=150)
    p.add_argument('--rpm', type=int, default=30)
    p.add_argument('--embedding-path', type=Path, default=ROOT / 'cup_mem/models/all-MiniLM-L6-v2')
    p.add_argument('--env-file', type=Path, default=ROOT / '.env')
    args = p.parse_args()
    if args.list:
        for name, item in read(ROOT / 'datasets/index.json')['scenarios'].items():
            print(name + ': ' + ', '.join(item['conditions']))
        return 0
    plan = build_plan(args)
    print(json.dumps(plan, indent=2), flush=True)
    if not args.execute:
        print('Plan only: no credentials, endpoint, embeddings or output directories accessed.')
        return 0
    return execute(plan, args)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
