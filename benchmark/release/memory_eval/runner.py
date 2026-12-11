"""Small common runner with cutoff-aware probing and incremental artifacts."""
from dataclasses import asdict, replace
import json
from pathlib import Path
from datetime import datetime, timezone
from threading import Lock
from .data import validate_sample


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class Journal:
    def __init__(self, directory, redact=lambda value: value):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.redact, self.lock = redact, Lock()

    def emit(self, event):
        with self.lock:
            with (self.directory / "events.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(self.redact({"timestamp": timestamp(), **event}), ensure_ascii=False) + "\n")

    def save(self, name, obj):
        (self.directory / name).write_text(json.dumps(self.redact(obj), ensure_ascii=False, indent=2), encoding="utf-8")


def run_sample(sample, methods, journal, session_mode="full", probe_labels=None, context=None):
    validate_sample(sample)
    methods = list(methods)
    if len({m.name for m in methods}) != len(methods):
        raise ValueError("Duplicate method names")
    selected = sample.selected_sessions(session_mode)
    probes = [p for p in sample.probes if probe_labels is None or p.label in probe_labels]
    if probe_labels and set(probe_labels) - {p.label for p in sample.probes}:
        raise ValueError("Unknown selected probe label")
    summary = {"uid": sample.uid, "session_mode": session_mode,
               "selected_session_indices": [s.index for s in selected], "methods": {}, "completed": False}
    journal.save("summary.json", summary)
    journal.save("public_inputs.json", {"uid": sample.uid, "sessions": [asdict(s) for s in selected],
                                       "probes": [asdict(p) for p in probes], "naive_timezone": sample.naive_timezone})
    # Reset every adapter before any method runs; shared extraction remains shared within a sample.
    for method in methods:
        method.reset()
        method.naive_timezone = sample.naive_timezone
        extractor = getattr(method, "extractor", None)
        if extractor is not None:
            extractor.cache.clear()
            extractor.evidence_bank.clear()
            extractor.naive_timezone = sample.naive_timezone
    for method in methods:
        result = {"ingested_sessions": [], "queries": [], "completed": False,
                  "ingestion_completed": False, "last_completed_session": None}
        summary["methods"][method.name] = result
        pending = list(probes)
        operation = {}

        def set_context(stage, **kwargs):
            operation.clear()
            operation.update(uid=sample.uid, method=method.name, stage=stage, **kwargs)
            if context is not None:
                context.clear()
                context.update(operation)

        def probe_until(cutoff):
            for probe in list(pending):
                if probe.history_cutoff <= cutoff:
                    seen = [s for s in selected if s.index in result["ingested_sessions"]]
                    probe_for_call = replace(probe, available_through=seen[-1].timestamp if seen else None,
                                             naive_timezone=sample.naive_timezone)
                    # Optional write-side clock transition receives no question/probe content.
                    if hasattr(method, "advance_time") and probe.query_time is not None:
                        set_context("public_clock", query_label=probe.label)
                        before_clock = method.snapshot()
                        clock_trace = method.advance_time(probe.query_time)
                        if clock_trace is not None:
                            sequence = len(result["queries"])
                            journal.save(f"{method.name}_clock{sequence}_before.json", before_clock)
                            journal.save(f"{method.name}_clock{sequence}_after.json", method.snapshot())
                            journal.emit({"event": "clock_update", "method": method.name, "trace": clock_trace})
                    set_context("query", query_label=probe.label)
                    try:
                        answer = method.answer(probe_for_call)
                    except ValueError as exc:
                        failed_answer = getattr(exc, "answer_diagnostic", None)
                        if failed_answer is None:
                            raise
                        result.setdefault("probe_failures", []).append(failed_answer)
                        journal.emit({"event": "query_validation_failure", "method": method.name, **failed_answer})
                        journal.save("summary.json", summary)
                        pending.remove(probe)
                        continue
                    result["queries"].append(answer)
                    journal.emit({"event": "query", "method": method.name, **answer})
                    journal.save("summary.json", summary)
                    pending.remove(probe)

        try:
            for session in selected:
                probe_until(session.index - 1)
                set_context("session", session_index=session.index)
                before = method.snapshot()
                # Save before ingestion: survives an interrupted/failed write.
                journal.save(f"{method.name}_s{session.index}_before.json", before)
                trace = method.ingest(session)
                after = method.snapshot()
                journal.save(f"{method.name}_s{session.index}_after.json", after)
                for phase, state in trace.get("phase_snapshots", {}).items():
                    journal.save(f"{method.name}_s{session.index}_{phase}.json", state)
                trace = {k: v for k, v in trace.items() if k != "phase_snapshots"}
                journal.emit({"event": "session", "method": method.name, "session_index": session.index,
                              "trace": trace})
                result["ingested_sessions"].append(session.index)
                result["last_completed_session"] = session.index
                journal.save("summary.json", summary)
            result["ingestion_completed"] = True
            probe_until(len(sample.sessions) - 1)
            journal.save(f"{method.name}_final.json", method.snapshot())
            result["completed"] = not bool(result.get("probe_failures"))
            journal.save("summary.json", summary)
        except Exception as exc:
            # Provider exceptions can contain endpoint credentials: never serialize their text.
            status = getattr(exc, "status_code", None)
            revision = getattr(exc, "revision_diagnostic", None)
            unresolved = isinstance(revision, dict) and revision.get("revision_status") == "unresolved" and revision.get("committed") is False
            result["failure"] = {**operation, "kind": "unresolved_revision" if unresolved else "provider_http_503" if status == 503 else "fatal_error",
                                 "error_type": type(exc).__name__, "status_code": status}
            if getattr(exc, "revision_diagnostic", None) is not None:
                result["failure"]["revision_diagnostic"] = exc.revision_diagnostic
                journal.save(f"{method.name}_unresolved.json", method.snapshot())
            journal.emit({"event": "error", **result["failure"]})
            journal.save("summary.json", summary)
            if status != 503 and not unresolved:
                raise
            # Never continue ingestion/probing this method after a failed operation.
            continue
    summary["finished"] = True
    summary["completed"] = all(r["completed"] for r in summary["methods"].values())
    journal.save("summary.json", summary)
    return summary
