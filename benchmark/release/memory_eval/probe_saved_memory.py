"""Independent query-only probes from completed ingestion artifacts. Plan by default.

This is not ingestion resume: every probe starts from the same ingestion snapshot.
Existing adapters own retrieval, prompts and answers. No judge or gold is loaded.
"""
import argparse
import copy
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import threading

from .data import Probe, Session, assert_query_knowledge

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
VERSION = "independent_saved_memory_v1"
METHODS = ("append_only", "latest_fact", "cupmem", "evidence_triggered_review_v1",
           "evidence_triggered_review_control_v1", "append_only_full_context_v1", "latest_fact_full_context_v1")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def full_context_implementation(policy):
    """Load the recorded adapter exactly, including preserved historical versions."""
    from .full_context_baselines import FullContextMethod
    digest = policy['source_hashes']['full_context_baselines.py']
    current = ROOT / 'full_context_baselines.py'
    if sha(current) == digest:
        return FullContextMethod, current
    if not re.fullmatch(r'[a-f0-9]{64}', digest):
        raise ValueError('Invalid full-context implementation hash')
    archived = ROOT / 'versions' / f'full_context_baselines_{digest}.py'
    if not archived.exists() or sha(archived) != digest:
        raise ValueError('Exact saved full-context implementation is unavailable')
    import importlib.util
    spec = importlib.util.spec_from_file_location(f'memory_eval._full_context_{digest}', archived)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.FullContextMethod, archived


def indexed(rows, key):
    result = {r[key]: r for r in rows}
    if len(result) != len(rows):
        raise ValueError(f"Duplicate {key} in saved memory")
    return result


def native_store(snapshot):
    from cup_mem.store_layer import ProfileStore
    from cup_mem.memory.models import ProfileItem, UnknownCurrent, StaleSupportLink
    store = ProfileStore()
    for group, rows in snapshot["active_profile"].items():
        # Native snapshots retain empty groups and their insertion order, too.
        bucket, track = group.split("/", 1)
        store.active_items[(bucket, track)] = []
        for row in rows:
            item = ProfileItem(**row)
            if group != f"{item.bucket}/{item.local_track}":
                raise ValueError("CUPMem profile group disagrees with item")
            store.active_items[(item.bucket, item.local_track)].append(item)
    store.stale_archive = [ProfileItem(**r) for r in snapshot["stale_archive"]]
    store.unknown_current = {(r["bucket"], r["local_track"]): UnknownCurrent(**r)
                             for r in snapshot["unknown_current"]}
    store.stale_support_links = [StaleSupportLink(**r) for r in snapshot["stale_support_links"]]
    if store.to_snapshot() != snapshot:
        raise ValueError("CUPMem profile did not round-trip exactly")
    return store


def native_records(traces, snapshot):
    """Restore query-visible evidence, not rejected proposals or diagnostic_view."""
    from cup_mem.pipeline import CupMemEngine
    from cup_mem.memory.models import maybe_dict_list
    # Only the existing deterministic sanitizers are used on saved raw outputs.
    # No constructor, session processing, model call, or embedding load occurs.
    sanitizer = CupMemEngine.__new__(CupMemEngine)
    sanitizer._chunk_counter = sanitizer._delta_counter = 0
    chunks, deltas = [], []
    for trace in traces:
        session_chunks = []
        for row in maybe_dict_list(trace["chunker_raw_payload"].get("chunks", [])):
            chunk = sanitizer._sanitize_chunk(row, trace["session_id"], {t["turn_id"] for t in trace["user_turns"]})
            if chunk is not None:
                session_chunks.append(chunk)
        # Traces omit auxiliary fields; recover them from the original raw output.
        # op_hint can occur in query-visible linking_delta.to_dict().
        saved_chunks = [{k: v for k, v in r.items() if k != "debug_trace"} for r in trace["chunks"]]
        if [sanitizer._chunk_trace_dict(c) for c in session_chunks] != saved_chunks:
            raise ValueError("CUPMem raw chunks disagree with saved sanitized chunks")
        chunks.extend(session_chunks)
        proposed = indexed([r["delta"] for r in trace["delta_logs"]], "delta_id")
        raw_deltas = maybe_dict_list(trace["delta_extractor_raw_payload"].get("deltas", []))
        raw_indices = {r["delta_id"]: r["raw_delta_index"] for r in trace["delta_filter_logs"] if r.get("delta_id")}
        accepted = trace["accepted_semantic_delta_ids"]
        if len(set(accepted)) != len(accepted) or set(accepted) - proposed.keys():
            raise ValueError("CUPMem accepted delta missing from trace")
        # Writer preserves delta-result order, which delta_logs also retains.
        for did, row in proposed.items():
            if did in accepted:
                sanitizer._delta_counter = int(did.rsplit("_", 1)[1]) - 1
                raw = raw_deltas[raw_indices[did] - 1]
                delta = sanitizer._sanitize_delta(raw, trace["session_id"],
                    {c.chunk_id: c for c in session_chunks}, session_time=trace["session_time"])
                if delta is None or sanitizer._delta_trace_dict(delta) != {k: v for k, v in row.items() if k != "debug_trace"}:
                    raise ValueError("CUPMem raw delta disagrees with accepted saved delta")
                deltas.append(delta)
    cids = indexed([c.to_dict() for c in chunks], "chunk_id")
    dids = indexed([d.to_dict() for d in deltas], "delta_id")
    for d in deltas:
        if set(d.evidence_chunk_ids) - cids.keys():
            raise ValueError("CUPMem delta references unavailable chunks")
    items = [r for group in snapshot["active_profile"].values() for r in group] + snapshot["stale_archive"]
    indexed(items, "item_id")
    for item in items:
        if set(item["source_delta_ids"]) - dids.keys() or set(item["evidence_chunk_ids"]) - cids.keys():
            raise ValueError("CUPMem item provenance is incomplete")
    # Native unknown records can name an invalidation proposal, despite the field's name.
    invalidations = {r["proposal"]["proposal_id"] for t in traces for r in t["invalidation_logs"]}
    for item in snapshot["unknown_current"]:
        if item["invalidated_by_delta_id"] and item["invalidated_by_delta_id"] not in dids.keys() | invalidations:
            raise ValueError("CUPMem unknown-state provenance is incomplete")
    for link in snapshot["stale_support_links"]:
        if link["linking_delta_id"] not in dids or link["stale_item_id"] not in {r["item_id"] for r in items}:
            raise ValueError("CUPMem stale support provenance is incomplete")
    native_store(snapshot)
    return chunks, deltas


@dataclass
class SavedSource:
    method: str
    run: Path
    public: dict
    manifest: dict
    snapshot: dict
    sessions: list
    traces: list
    provenance: dict


def load_source(method, run, sample_dir="sample_0"):
    if method not in METHODS or not re.fullmatch(r"sample_\d+", sample_dir):
        raise ValueError("Unsupported method or sample directory")
    run = Path(run).resolve()
    directory = run / sample_dir
    public = read(directory / "public_inputs.json")
    summary = read(directory / "summary.json")
    manifest = read(run / "manifest.json")
    state = summary["methods"][method]
    sessions = [Session(r["index"], tuple(r["messages"]), r.get("timestamp")) for r in public["sessions"]]
    indices = [s.index for s in sessions]
    if (not sessions or indices != sorted(set(indices)) or not state.get("ingestion_completed")
            or state["ingested_sessions"] != indices or state["last_completed_session"] != indices[-1]
            or summary["selected_session_indices"] != indices or summary["uid"] != public["uid"]):
        raise ValueError(f"{method}: saved ingestion is incomplete or inconsistent; cannot query full sample")
    snapshot_path = directory / f"{method}_s{indices[-1]}_after.json"
    snapshot = read(snapshot_path)
    # Never use *_final: dependency-aware answers can cache beliefs there.
    traces = []
    if method == "cupmem":
        with (directory / "events.jsonl").open(encoding="utf-8") as stream:
            events = [json.loads(line) for line in stream if line.strip()]
        events = [e for e in events if e.get("event") == "session" and e.get("method") == method]
        if [e["session_index"] for e in events] != indices:
            raise ValueError("CUPMem session trace coverage/order is incomplete")
        traces = [e["trace"] for e in events]
        for trace, session in zip(traces, sessions):
            if (trace["session_id"] != session.session_id or trace["session_index"] != session.index
                    or trace["session_time"] != (session.timestamp or "")):
                raise ValueError("CUPMem trace disagrees with public session metadata")
        if traces[-1]["profile_snapshot_after_session"] != snapshot["native"]:
            raise ValueError("CUPMem trace and ingestion snapshot disagree")
        native_records(traces, snapshot["native"])
    elif method.startswith("evidence_triggered_review"):
        if snapshot["version"] != method or any(b["origin"] != "ingestion" for b in snapshot["beliefs"]):
            raise ValueError("Dependency snapshot has wrong version or contains query-cached beliefs")
        expected = [e for s in sessions for e in s.evidence()]
        if snapshot["observations"] != expected:
            raise ValueError("Dependency observations disagree with public evidence")
    else:
        from .core import Memory
        indexed(snapshot["memories"], "id")
        for row in snapshot["memories"]:
            memory = Memory(**row)
            if any(s["session_index"] not in indices for s in memory.sources):
                raise ValueError("Observation memory source outside ingested sessions")
    # Require recorded implementation hashes to match; do not silently migrate memory.
    recorded = manifest.get("cupmem_sources", {}) if method == "cupmem" else {}
    hashes = {str(REPO / p): digest for p, digest in recorded.items()}
    if method == "cupmem" and not hashes:
        raise ValueError("CUPMem source hashes missing")
    if method.startswith("evidence_triggered_review"):
        hashes = {str(ROOT / p): digest for p, digest in
                  manifest["evidence_triggered_review_policy"]["source_hashes"].items()}
    if method.endswith('_full_context_v1'):
        hashes = {str(ROOT / p): digest for p, digest in manifest['full_context_policy']['source_hashes'].items()}
        _, implementation_path = full_context_implementation(manifest['full_context_policy'])
        if implementation_path != ROOT / 'full_context_baselines.py':
            hashes[str(implementation_path)] = hashes.pop(str(ROOT / 'full_context_baselines.py'))
    for path, digest in hashes.items():
        if sha(path) != digest:
            raise ValueError(f"Saved implementation hash differs: {Path(path).name}")
    files = [run / "manifest.json", directory / "public_inputs.json", directory / "summary.json", snapshot_path]
    if method == "cupmem":
        files.append(directory / "events.jsonl")
    provenance = {"method": method, "run": str(run), "snapshot": str(snapshot_path),
                  "artifact_hashes": {str(p): sha(p) for p in files},
                  "verified_implementation_hashes": hashes,
                  "historical_source_hash_coverage": "recorded CUPMem sources" if method == "cupmem" else
                     "recorded full-context adapter dependencies" if method.endswith('_full_context_v1') else
                     "recorded review adapter dependencies" if hashes else "baseline adapter hashes absent from old manifest"}
    source = SavedSource(method, run, public, manifest, snapshot, sessions, traces, provenance)
    if method != "cupmem":
        restore(source, None, None)  # Preflight round-trip, before any API/embedding setup.
    return source


def restore(source, llm, retriever, native_engine=None):
    """Fresh mutable state per question. Shared LLM/retriever contain no memory state."""
    state = copy.deepcopy(source.snapshot)
    top_k = source.manifest["top_k_observation_baselines"]
    if source.method == "cupmem":
        from .methods import NativeCupMem
        if native_engine is None:
            raise ValueError("CUPMem requires its normally configured native engine")
        native_engine.reset()
        native_engine.llm = llm
        native_engine.store = native_store(state["native"])
        native_engine.chunk_bank, native_engine.delta_store = native_records(source.traces, state["native"])
        method = NativeCupMem(native_engine)
    elif source.method.startswith("evidence_triggered_review"):
        from .evidence_triggered_review import EvidenceTriggeredReview
        method = EvidenceTriggeredReview(llm, retriever, top_k, state["review_enabled"])
        method.observations = indexed(state["observations"], "id")
        method.beliefs = indexed(state["beliefs"], "id")
        method.reverse = {k: set(v) for k, v in state["support_index"].items()}
        method.changes, method.events, method.calls = state["reviews"], state["events"], state["calls"]
        if method.name != source.method or method.snapshot() != state:
            raise ValueError("Dependency memory did not round-trip exactly")
    elif source.method.endswith('_full_context_v1'):
        from .core import Memory
        FullContextMethod, _ = full_context_implementation(source.manifest['full_context_policy'])
        method = FullContextMethod(source.method, None, llm)
        method.memories = [Memory(**r) for r in state['memories']]
        method.replacements = state['replacements']
        if state.get('version') != source.method or method.snapshot() != state:
            raise ValueError('Full-context memory did not round-trip exactly')
    else:
        from .core import Memory, ObservationMethod
        method = ObservationMethod(source.method, None, llm, retriever, top_k)
        method.memories = [Memory(**r) for r in state["memories"]]
        if method.snapshot() != state:
            raise ValueError("Observation memory did not round-trip exactly")
    method.sessions = list(source.sessions)
    method.naive_timezone = source.public.get("naive_timezone")
    return method


def load_probes(source, path=None, labels=None):
    rows = read(path) if path else source.public["probes"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("Probe file must be a nonempty list of public Probe records")
    allowed = {f.name for f in fields(Probe)}
    probes = []
    for row in rows:
        if not isinstance(row, dict) or set(row) - allowed:
            raise ValueError("Only public Probe fields allowed; no answers, gold or private annotations")
        p = Probe(**row)
        if (not isinstance(p.label, str) or not p.label or not isinstance(p.text, str) or not p.text.strip()
                or not isinstance(p.type, str) or not p.type or type(p.history_cutoff) is not int
                or p.history_cutoff != source.sessions[-1].index
                or any(v is not None and (not isinstance(v, str) or not v.strip()) for v in (p.query_time, p.historical_time))
                or p.retrieval_intent not in {"auto", "current", "historical", "all_history"}):
            raise ValueError("Invalid probe or cutoff; this runner uses completed ingestion only")
        if p.naive_timezone is not None and p.naive_timezone != source.public.get("naive_timezone"):
            raise ValueError("Probe timezone conflicts with saved interpretation policy")
        p = replace(p, available_through=source.sessions[-1].timestamp,
                    naive_timezone=source.public.get("naive_timezone"))
        assert_query_knowledge(p, source.sessions, p.naive_timezone)
        if p.historical_time is not None and p.resolved_intent == "current":
            raise ValueError("Historical time contradicts retrieval intent")
        probes.append(p)
    if len({p.label for p in probes}) != len(probes) or (labels and set(labels) - {p.label for p in probes}):
        raise ValueError("Duplicate or unknown probe label")
    return [p for p in probes if not labels or p.label in labels]


def run_queries(sources, probes, llm, retrievers, journal, context, engines=None, quota=None):
    """Offline-testable execution loop. Never invokes an ingestion method."""
    from .runtime import BudgetExceeded
    summary = {"uid": sources[0].public["uid"], "protocol": VERSION, "methods": {}, "completed": False}
    journal.save("public_inputs.json", {**sources[0].public, "probes": [asdict(p) for p in probes]})
    for source in sources:
        result = {"queries": [], "probe_failures": [], "restored_session_indices": [s.index for s in source.sessions],
                  "ingestion_calls": 0, "ingestion_completed": True, "completed": False}
        summary["methods"][source.method] = result
        for number, probe in enumerate(probes):
            context.clear()
            context.update(uid=summary["uid"], method=source.method, stage="query", query_label=probe.label)
            try:
                if quota and quota.request_budget is not None and quota.attempts >= quota.request_budget:
                    raise BudgetExceeded("Configured request budget exhausted")
                method = restore(source, llm, retrievers.get(source.method), (engines or {}).get(source.method))
                p = replace(probe, available_through=source.sessions[-1].timestamp,
                            naive_timezone=source.public.get("naive_timezone"))
                assert_query_knowledge(p, method.sessions, method.naive_timezone)
                journal.save(f"{source.method}_q{number}_before.json", method.snapshot())
                answer = method.answer(p)
                result["queries"].append(answer)
                journal.emit({"event": "query", "method": source.method, **answer})
                journal.save(f"{source.method}_q{number}_after.json", method.snapshot())
                if answer.get("evaluation_status", {}).get("output_status") == "processing_failure":
                    errors = answer.get("citation_validation", {}).get("errors", [])
                    failure = {**context, "probe": asdict(p), "kind": "provider_http_503" if any(
                        e.get("status_code") == 503 for e in errors) else "adapter_processing_failure", "errors": errors}
                    result["probe_failures"].append(failure)
                    journal.emit({"event": "error", **failure})
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                failure = {**context, "probe": asdict(probe), "error_type": type(exc).__name__, "status_code": status,
                           "kind": "budget" if isinstance(exc, BudgetExceeded) else
                           "provider_http_503" if status == 503 else "provider" if status else "query_failure"}
                result["probe_failures"].append(failure)
                journal.emit({"event": "error", **failure})
            journal.save("summary.json", summary)
        # Completion here means executed, never correctness or successful requested action.
        result["completed"] = not result["probe_failures"]
    summary["completed"] = all(r["completed"] for r in summary["methods"].values())
    summary["finished"] = True
    journal.save("summary.json", summary)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", action="append", required=True, metavar="METHOD=RUN_DIR")
    parser.add_argument("--sample-dir", default="sample_0")
    parser.add_argument("--probes-file", help="JSON list of public Probe records; replaces saved probes")
    parser.add_argument("--probe", action="append", help="Filter labels; repeat as needed")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output-dir")
    parser.add_argument("--env-file", default=str(REPO / "STALE" / ".env"))
    parser.add_argument("--embedding-device", default="cpu")
    parser.add_argument("--rpm", type=int)
    parser.add_argument("--tpm", type=int)
    parser.add_argument("--request-budget", type=int)
    args = parser.parse_args(argv)
    sources = []
    for spec in args.source:
        if "=" not in spec:
            parser.error("--source requires METHOD=RUN_DIR")
        method, path = spec.split("=", 1)
        sources.append(load_source(method, path, args.sample_dir))
    if len({s.method for s in sources}) != len(sources):
        parser.error("Duplicate method")
    if len({s.manifest["model"] for s in sources}) != 1:
        parser.error("Source runs used different answer models")
    if any(s.public["uid"] != sources[0].public["uid"] or s.public["sessions"] != sources[0].public["sessions"] for s in sources):
        parser.error("Sources must contain identical public sessions from the same sample")
    probes = load_probes(sources[0], args.probes_file, args.probe)
    for source in sources[1:]:
        for p in probes:
            assert_query_knowledge(p, source.sessions, source.public.get("naive_timezone"))
    output = (Path(args.output_dir) if args.output_dir else ROOT / "runs" /
              ("query_only_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f"))).resolve()
    if ROOT not in output.parents or output.exists() or any(s.run == output or s.run in output.parents for s in sources):
        parser.error("Output must be a new directory inside memory_eval and outside source runs")
    plan = {"protocol": VERSION, "execute": args.execute, "ingestion_calls": 0,
            "methods": [s.method for s in sources], "probes": [p.label for p in probes],
            "sources": [s.provenance for s in sources],
            "output_dir": str(output), "judge_calls": 0,
            "cost_note": "append/latest/review: one logical answer call per probe; CUPMem: native multi-call query path; retries consume budget"}
    print(json.dumps(plan, indent=2))
    if not args.execute:
        return 0
    if args.rpm is None or args.request_budget is None:
        parser.error("--execute requires --rpm and --request-budget")
    from .run import read_environment
    from .runtime import ContextClient, Quota, instrumented_factory, redactor
    from .runner import Journal
    quota = Quota(args.rpm, args.tpm, args.request_budget)
    model, key, url = read_environment(args.env_file)
    if any(s.manifest["model"] != model for s in sources):
        parser.error("Configured TARGET_MODEL differs from saved run model")
    from openai import OpenAI
    from cup_mem.llm_layer.client import LLMClient
    from cup_mem.pipeline import CupMemEngine
    from cup_mem.retrieval.embedding import build_retriever
    redact = redactor([key, url])
    journal = Journal(output, redact)
    context, local = {}, threading.local()
    llm = ContextClient(LLMClient(model=model, api_key=key, base_url=url.rstrip("/"), cache_dir=output / "cache",
        openai_cls=instrumented_factory(OpenAI, quota, journal, context, local)), local)
    manifest = {**plan, "model": model, "rpm": args.rpm, "tpm": args.tpm, "request_budget": args.request_budget,
                "embedding_device": args.embedding_device, "source_settings": [{"method": s.method,
                    "top_k": s.manifest["top_k_observation_baselines"], "embedding_path": s.manifest["embedding_path"],
                    "naive_timezone": s.public.get("naive_timezone")} for s in sources],
                "harness_sha256": sha(__file__), "adapter_source_hashes": {str(p.relative_to(REPO)): sha(p)
                for p in ROOT.glob("*.py")}, "probe_records": [asdict(p) for p in probes],
                "probes_file_sha256": sha(args.probes_file) if args.probes_file else None}
    journal.save("manifest.json", manifest)
    try:
        retrievers, engines, by_path = {}, {}, {}
        for source in sources:
            path = source.manifest["embedding_path"]
            if source.method == "cupmem":
                engines[source.method] = CupMemEngine(llm=llm, embedding_model_path=path,
                                                       embedding_device=args.embedding_device)
            elif not source.method.endswith('_full_context_v1'):
                if path not in by_path:
                    by_path[path] = build_retriever(path, device=args.embedding_device)
                retrievers[source.method] = by_path[path]
            else:
                retrievers[source.method] = None
        result = run_queries(sources, probes, llm, retrievers, Journal(output / "sample_0", redact), context, engines, quota)
        journal.save("summary.json", {"completed": result["completed"], "finished": True,
            "samples": [{"uid": result["uid"], "directory": "sample_0", "completed": result["completed"]}]})
    finally:
        journal.save("usage.json", {"provider_attempts": quota.attempts, "ingestion_calls": 0,
            "native_client_summary": llm.get_usage_summary(), "logical_calls": llm.get_call_records()})
    print(f"Results: {output}")
    return 0 if result["completed"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, FileNotFoundError) as exc:
        print(f"Cannot restore/query saved memory: {exc}")
        raise SystemExit(1) from None
    except Exception as exc:
        print(f"Stopped: {type(exc).__name__}. Check local diagnostic artifacts.")
        raise SystemExit(1) from None
