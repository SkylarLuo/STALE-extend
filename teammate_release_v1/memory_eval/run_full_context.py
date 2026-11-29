"""Full-context observation baselines. Read-only plan unless --execute is supplied."""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import threading

from .data import load_samples, validate_sample
from .runner import Journal, run_sample

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent


def arguments():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-path", action="append", required=True, help="Repeat for additional JSON paths")
    p.add_argument("--sample-index", type=int, default=0, help="Applied separately to each dataset")
    p.add_argument("--sample-uid", help="Select by UID instead of index")
    p.add_argument("--methods", nargs="+", choices=["append_only_full_context_v1", "latest_fact_full_context_v1"], default=["append_only_full_context_v1", "latest_fact_full_context_v1"])
    p.add_argument("--reuse-observations-from", help="Completed append_only run; new full-context methods only")
    p.add_argument("--session-mode", choices=["full", "relevant_only"], default="full")
    p.add_argument("--probe", action="append", help="Optional probe label filter; repeat to select multiple")
    p.add_argument("--retrieval-intent", choices=["current", "historical", "all_history"],
                   help="Explicit public retrieval intent for selected probes, independent of evaluation dimension")
    p.add_argument("--execute", action="store_true")
    p.add_argument("--ingestion-only", action="store_true", help="Prepare ingestion snapshots without answering probes")
    p.add_argument("--output-dir", help="Must resolve inside memory_eval; default runs/<timestamp>")
    p.add_argument("--env-file", default=str(REPO / "STALE" / ".env"))
    p.add_argument("--embedding-model-path", default=str(REPO / "cup_mem" / "models" / "all-MiniLM-L6-v2"))
    p.add_argument("--embedding-device", default="cpu")
    p.add_argument("--naive-timezone", choices=["UTC"], help="Explicit interpretation for unzoned timestamps; never inferred")
    p.add_argument("--top-k", type=int, default=8, help="Ranked external adapters only; ignored by full-context baselines; native thresholds unchanged")
    p.add_argument("--rpm", type=int, help="Explicit request ceiling across this process")
    p.add_argument("--tpm", type=int, help="Optional input-token ceiling, using conservative reservations")
    p.add_argument("--request-budget", type=int, help="Explicit remaining request allowance for this invocation")
    p.add_argument("--retry-cooldown", type=float, default=60, help="Minimum cooldown after provider 429, seconds")
    return p, p.parse_args()


def read_environment(path):
    # Read-only; process environment wins. Never serialize credentials into a manifest.
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
    names = ("TARGET_MODEL", "OPENAI_API_KEY", "OPENAI_BASE_URL")
    values = [os.environ.get(name, "").strip() for name in names]
    if not all(values):
        raise ValueError("Configure TARGET_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL")
    return values


def main():
    parser, args = arguments()
    from .full_context_baselines import METHODS as FULL_METHODS, FullContextMethod, ReusedObservationExtractor, provenance as full_provenance
    if args.ingestion_only and args.probe:
        parser.error("--ingestion-only cannot be combined with --probe")
    if args.sample_index < 0 or args.top_k <= 0 or args.retry_cooldown < 0:
        parser.error("Index must be nonnegative, top-k positive, cooldown nonnegative")
    selected, plan = [], []
    for path in args.data_path:
        samples = load_samples(path, args.naive_timezone)
        matches = [s for s in samples if s.uid == args.sample_uid] if args.sample_uid else samples[args.sample_index:args.sample_index + 1]
        if len(matches) != 1:
            parser.error("Dataset selection must identify exactly one sample")
        sample = matches[0]
        if args.ingestion_only:
            sample = replace(sample, probes=())
        if args.retrieval_intent:
            sample = replace(sample, probes=tuple(replace(p, retrieval_intent=args.retrieval_intent)
                             if not args.probe or p.label in args.probe else p for p in sample.probes))
        validate_sample(sample)
        sessions = sample.selected_sessions(args.session_mode)
        if args.probe and set(args.probe) - {p.label for p in sample.probes}:
            parser.error("Unknown probe label")
        selected.append((Path(path).resolve(), sample))
        plan.append({"data_path": str(Path(path).resolve()), "uid": sample.uid, "total_sessions": len(sample.sessions),
                     "selected_sessions": len(sessions), "probes": [p.label for p in sample.probes if not args.probe or p.label in args.probe],
                     "query_protocols": {p.label: {"version": p.query_protocol_version, "retrieval_intent": p.resolved_intent}
                                         for p in sample.probes if not args.probe or p.label in args.probe}})
    reused = None
    if args.reuse_observations_from:
        from .probe_saved_memory import load_source
        if len(selected) != 1 or any(m not in FULL_METHODS for m in args.methods):
            parser.error("Observation reuse requires one sample and only full-context methods")
        reused = load_source('append_only', args.reuse_observations_from)
        sample = selected[0][1]
        if (reused.public['uid'] != sample.uid or reused.sessions != list(sample.selected_sessions(args.session_mode))
                or reused.public.get('naive_timezone') != sample.naive_timezone):
            parser.error("Saved observations require identical sample, selected sessions and timezone policy")
    print(json.dumps({"execute": args.execute, "methods": args.methods, "session_mode": args.session_mode,
                     "full_context_policy": full_provenance() if any(m in FULL_METHODS for m in args.methods) else None,
                     "reused_observations": reused.provenance if reused else None, "samples": plan}, indent=2))
    if not args.execute:
        return
    if args.rpm is None or args.request_budget is None:
        parser.error("--execute requires explicit --rpm and --request-budget; set --tpm if needed")
    from .runtime import Quota, ContextClient, instrumented_factory, redactor
    from .core import ObservationExtractor
    quota = Quota(args.rpm, args.tpm, args.request_budget)
    model, api_key, base_url = read_environment(args.env_file)
    if reused is not None and reused.manifest['model'] != model:
        parser.error('Configured model differs from saved observation extraction model')
    output = Path(args.output_dir) if args.output_dir else ROOT / "runs" / datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    output = output.resolve()
    if ROOT not in output.parents or output == ROOT:
        parser.error("Output must be a new directory inside memory_eval")
    if output.exists():
        parser.error("Output directory exists; choose a new directory")
    # Lazy imports: a plan and stdlib tests require neither SDK nor embedding packages.
    from openai import OpenAI
    from cup_mem.llm_layer.client import LLMClient
    redact = redactor([api_key, base_url])
    context, local = {}, threading.local()
    journal = Journal(output, redact)
    journal.save("manifest.json", {"model": model, "methods": args.methods, "session_mode": args.session_mode,
        "rpm": args.rpm, "tpm": args.tpm, "request_budget": args.request_budget,
        "http_503_policy": {"total_attempts": 3, "backoff_seconds": [60, 120], "jitter_seconds": [0, 2],
                            "scope": "all methods", "on_exhaustion": "continue independent methods and samples"},
        "top_k_observation_baselines": args.top_k, "embedding_path": str(Path(args.embedding_model_path).resolve()),
        "naive_timezone_policy": args.naive_timezone,
        "retrieval_intent_override": args.retrieval_intent,
        "query_protocol_policy": "verbatim_v2; essential_public_time_v2 only for missing public times",
        "extraction_slot_annotation_policy": "legacy annotations retained; not used for replacement",
        "full_context_policy": full_provenance() if any(m in FULL_METHODS for m in args.methods) else None,
        "reused_observations": reused.provenance if reused else None,
        "datasets": [{"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "uid": sample.uid} for path, sample in selected],
        "cupmem_sources": {str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (REPO / "cup_mem").rglob("*.py")}})
    llm = ContextClient(LLMClient(model=model, api_key=api_key, base_url=base_url.rstrip("/"), cache_dir=output / "cache",
        openai_cls=instrumented_factory(OpenAI, quota, journal, context, local, args.retry_cooldown)), local)
    extractor = ReusedObservationExtractor(reused) if reused else ObservationExtractor(llm)
    evaluation = {"completed": False, "finished": False, "samples": [], "failures": []}
    journal.save("summary.json", evaluation)
    try:
        for number, (_, sample) in enumerate(selected):
            methods = []
            for name in dict.fromkeys(args.methods):
                methods.append(FullContextMethod(name, extractor, llm))
            result = run_sample(sample, methods, Journal(output / f"sample_{number}", redact), args.session_mode, args.probe, context)
            evaluation["samples"].append({"uid": sample.uid, "directory": f"sample_{number}",
                "completed": result["completed"], "methods": {name: {k: v for k, v in state.items() if k != "queries"}
                                                          for name, state in result["methods"].items()}})
            evaluation["failures"].extend({"sample_directory": f"sample_{number}", **state["failure"]}
                for state in result["methods"].values() if "failure" in state)
            journal.save("summary.json", evaluation)
        evaluation["finished"] = True
        evaluation["completed"] = all(s["completed"] for s in evaluation["samples"])
    except Exception as exc:
        evaluation["fatal_error"] = {**context, "error_type": type(exc).__name__,
                                     "status_code": getattr(exc, "status_code", None)}
        raise
    finally:
        journal.save("summary.json", evaluation)
        journal.save("usage.json", {"provider_attempts": quota.attempts, "native_client_summary": llm.get_usage_summary(),
                                    "logical_calls": llm.get_call_records()})
    print(f"Results: {output}")
    if evaluation["failures"]:
        print(f"Finished with {len(evaluation['failures'])} failures; see summary.json.")
    return 0 if evaluation["completed"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        # Do not reveal provider error strings or endpoint credentials on the console.
        print(f"Stopped: {type(exc).__name__}. Check arguments and local diagnostic artifacts.")
        raise SystemExit(1) from None
