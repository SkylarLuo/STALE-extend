"""Optional current native CUPMem, independent probes; plan-only by default."""
import argparse
import copy
from dataclasses import asdict, replace
import json
from pathlib import Path
import re
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run_comparison import choose_sample


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--scenario', required=True)
    p.add_argument('--condition', choices=['d00', 'd10'], default='d00')
    p.add_argument('--model', required=True)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--run-id', default='cupmem_preview_001')
    p.add_argument('--request-budget', type=int, default=250)
    p.add_argument('--rpm', type=int, default=30)
    p.add_argument('--env-file', type=Path, default=ROOT / '.env')
    p.add_argument('--embedding-path', type=Path, default=ROOT / 'cup_mem/models/all-MiniLM-L6-v2')
    args = p.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', args.run_id):
        p.error('Use a simple new run-id')
    if not 1 <= args.request_budget <= 500 or args.rpm <= 0:
        p.error('Positive RPM and request-budget between 1 and 500 required')
    from memory_eval.experiment_spec import sample_from_spec
    from memory_eval.probe_saved_memory import sha, load_source, load_probes, run_queries
    sample_path = choose_sample(args.scenario, args.condition)
    sample = sample_from_spec({'sample': str(sample_path)})
    output = ROOT / 'memory_eval/runs/teammate_cupmem_v1' / args.run_id
    print(json.dumps(dict(protocol='teammate_native_cupmem_v1', execute=args.execute,
          sample=str(sample_path), uid=sample.uid, sessions=len(sample.sessions), probes=len(sample.probes),
          model=args.model, output_dir=str(output), request_budget=args.request_budget,
          native_pipeline='unchanged; fresh ingestion; independent probe restoration', judge_calls=0), indent=2), flush=True)
    if not args.execute:
        print('Plan only: no model, credentials, embedding load or output writes.')
        return 0
    if output.exists():
        raise ValueError('Existing run preserved; choose a new run-id for a deliberate new trial')
    from memory_eval.run import read_environment
    model, key, url = read_environment(args.env_file)
    if model != args.model:
        raise ValueError('--model and TARGET_MODEL must agree')
    from openai import OpenAI
    from cup_mem.llm_layer.client import LLMClient
    from cup_mem.pipeline import CupMemEngine
    from memory_eval.methods import NativeCupMem
    from memory_eval.experiment import ProgressJournal
    from memory_eval.runner import Journal, run_sample
    from memory_eval.runtime import Quota, ContextClient, redactor, instrumented_factory
    quota, context, local = Quota(rpm=args.rpm, request_budget=args.request_budget), {}, threading.local()
    journal = ProgressJournal(output, redactor([key, url]))
    llm = ContextClient(LLMClient(model=model, api_key=key, base_url=url.rstrip('/'), cache_dir=None,
        openai_cls=instrumented_factory(OpenAI, quota, journal, context, local)), local)
    engine = CupMemEngine(llm=llm, embedding_model_path=str(args.embedding_path.resolve()), embedding_device='cpu')
    ingestion = output / 'ingestion'
    ing = Journal(ingestion, redactor([key, url]))
    manifest = dict(model=model, embedding_path=str(args.embedding_path.resolve()),
                    top_k_observation_baselines=8,
                    cupmem_sources={str(f.relative_to(ROOT)): sha(f) for f in sorted((ROOT / 'cup_mem').rglob('*.py'))})
    ing.save('manifest.json', manifest)
    journal.save('manifest.json', dict(protocol='teammate_native_cupmem_v1', model=model,
        sample_sha256=sha(sample_path), request_budget=args.request_budget,
        embedding_path=str(args.embedding_path.resolve()), response_cache='disabled'))
    result = dict(completed=False, phase='ingestion')
    try:
        status = run_sample(replace(sample, probes=()), [NativeCupMem(engine)],
                            Journal(ingestion / 'sample_0', redactor([key, url])), context=context)
        if not status['completed']:
            result['reason'] = 'Incomplete ingestion; no probes launched'
            return 1
        source = load_source('cupmem', ingestion)
        # The ingestion-only view contained no questions. Add this sample's public
        # probes for independent answering without mutating any saved input.
        query_source = copy.copy(source)
        query_source.public = {**source.public, 'probes': [asdict(q) for q in sample.probes]}
        probes = load_probes(query_source)
        result = run_queries([source], probes, llm, {'cupmem': None},
                             Journal(output / 'probes', redactor([key, url])), context,
                             engines={'cupmem': engine}, quota=quota)
        return 0 if result['completed'] else 1
    finally:
        journal.save('summary.json', result)
        journal.save('usage.json', dict(provider_attempts=quota.attempts,
                     logical_calls=llm.get_call_records(), native_client_summary=llm.get_usage_summary()))
        print('Preserved native CUPMem output: ' + str(output), flush=True)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
