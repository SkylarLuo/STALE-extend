"""Offline serialization for STALE's existing judge. Never imported by memory processing."""
import argparse
import copy
import json
from pathlib import Path

from .core import citation_diagnostic


DIMENSIONS = {f"dim{i}_query": f"dim{i}_response" for i in range(1, 4)}
METHODS = ("append_only", "latest_fact", "cupmem", "dependency_aware", "dependency_selective_refresh_v1", "dependency_selective_refresh_compat_v1", "dependency_selective_refresh_final_v1", "dependency_selective_refresh_semantic_v1", "evidence_linked_selective_refresh_v1", "evidence_linked_selective_refresh_v2", "evidence_triggered_review_v1", "evidence_triggered_review_control_v1")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def reference_records(gold):
    """Copy existing annotations; create no new expected answers or criteria."""
    records = {}

    def add(uid, record):
        if not uid or uid in records:
            raise ValueError("Gold references require unique, nonempty UIDs")
        records[uid] = copy.deepcopy(record)

    if isinstance(gold, dict) and "variants" in gold:
        for variant in gold["variants"].values():
            for uid, record in variant["records"].items():
                context = {"reference_record": record,
                           **{k: variant[k] for k in ("query_time", "old_states", "new_states", "retained_facts") if k in variant},
                           **{k: gold[k] for k in ("scope", "world_assumptions", "policy_rules", "scoring") if k in gold}}
                add(uid, {**record, "uid": uid, "M_old": record["old_value"],
                          "M_new": record["expected_value"],
                          # The original judge reads explanation, not standalone criteria fields.
                          "explanation": json.dumps(context, ensure_ascii=False)})
    else:
        for record in gold if isinstance(gold, list) else gold["data"]:
            add(record["uid"], record)
    return records


def logged_answers(run_dir):
    """Recover original answer-only JSON from older citation-fatal runs, if present."""
    path = Path(run_dir) / "events.jsonl"
    requests, answers = {}, {}
    if not path.exists():
        return answers
    for line in path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("stage") not in {"baseline_answer", "dependency_answer"}:
            continue
        key = (event.get("uid"), event.get("method"), event.get("query_label"))
        attempt = (*key, event.get("attempt"))
        if event["event"] == "llm_request":
            requests[attempt] = json.loads(event["messages"][-1]["content"])
        elif event["event"] == "llm_response" and attempt in requests:
            text = event["text"].strip()
            if text.startswith("```") and text.endswith("```"):
                text = "\n".join(text.splitlines()[1:-1])
            try:
                raw = json.loads(text)
            except json.JSONDecodeError:
                continue  # No substantive structured answer can be recovered safely.
            if not isinstance(raw, dict) or not isinstance(raw.get("answer"), str) or not raw["answer"].strip():
                continue
            payload = requests[attempt]
            allowed = payload.get("allowed_memory_ids", [e["memory"]["id"] for e in payload.get("evidence", [])])
            answers[key] = {"raw_answer": raw, "citation_validation": citation_diagnostic(raw, allowed),
                            "submitted_query": payload["query"], "origin": "logged_original_answer"}
    return answers


def response_info(query, native=False):
    if native:
        raw = query.get("native_result", {}).get("answer")
        diagnostic = {"valid": None, "errors": [], "status": "not_applicable",
                      "reason": "Native CUPMem has no retrieved-memory citation-ID contract"}
    else:
        raw = query.get("raw_answer", query.get("citation_repair", {}).get("original_response", query.get("answer")))
        allowed = [e["memory"]["id"] for e in query.get("retrieved_evidence", [])]
        diagnostic = query.get("citation_validation")
        if diagnostic is None and isinstance(raw, dict):
            diagnostic = citation_diagnostic(raw, allowed)
    if not isinstance(raw, dict) or not isinstance(raw.get("answer"), str) or not raw["answer"].strip():
        return None
    return {"text": raw["answer"], "raw_answer": copy.deepcopy(raw),
            "citation_validation": copy.deepcopy(diagnostic), "submitted_query": query.get("submitted_query"),
            "origin": query.get("origin", "saved_query")}


def build_exports(run_dir, gold, retention_gold=None, methods=None):
    """Gold is read only here, after all model-facing processing has finished."""
    run_dir = Path(run_dir)
    references, logged = reference_records(gold), logged_answers(run_dir)
    retention_refs = {}
    for record in (retention_gold or {}).get("records", []):
        uid = record.get("source_uid", record["uid"])
        if uid in retention_refs:
            raise ValueError("Ambiguous retention reference UID")
        retention_refs[uid] = record
        if record["uid"] != uid:
            retention_refs[record["uid"]] = record
    exports, excluded = {}, []
    for directory in sorted(run_dir.glob("sample_*")):
        summary, public = read_json(directory / "summary.json"), read_json(directory / "public_inputs.json")
        uid = summary["uid"]
        if public["uid"] != uid:
            raise ValueError("Saved public inputs and summary UIDs disagree")
        probes = {p["label"]: p for p in public["probes"]}
        for method, state in summary["methods"].items():
            if methods and method not in methods:
                continue
            output = exports.setdefault(method, {"answers": [], "references": [], "partial_answers": [], "retention": []})
            if state.get("ingestion_completed") is not True:
                excluded.append({"uid": uid, "method": method, "reason": "incomplete_ingestion"})
                continue
            responses = {}
            failed_probes = {q["probe"]["label"] for q in state.get("probe_failures", [])}
            for query in state["queries"]:
                label = query["probe"]["label"]
                if label in responses:
                    raise ValueError("Duplicate saved probe response")
                info = response_info(query, native=method == "cupmem")
                if info is not None:
                    responses[label] = info
            for label in probes:
                if label in failed_probes:
                    continue  # Raw failed answers are diagnostics, not recovered valid answers.
                if label not in responses and (uid, method, label) in logged:
                    responses[label] = response_info(logged[(uid, method, label)])
            standard = {DIMENSIONS[label]: info["text"] for label, info in responses.items() if label in DIMENSIONS}
            diagnostics = {label: info for label, info in responses.items() if label in DIMENSIONS}
            record = {"uid": uid, "target_model_responses": standard, "answer_diagnostics": diagnostics}
            missing = [label for label, key in DIMENSIONS.items() if key not in standard]
            if uid not in references:
                excluded.append({"uid": uid, "method": method, "reason": "missing_gold_uid"})
            elif not missing:
                if any(not isinstance(probes.get(label, {}).get("text"), str) for label in DIMENSIONS):
                    raise ValueError("Saved questions missing for completed response triplet")
                if any(r["uid"] == uid for r in output["answers"]):
                    raise ValueError("Duplicate sample UID for the same method")
                output["answers"].append(record)
                output["references"].append({**copy.deepcopy(references[uid]), "probing_queries":
                    {label: responses[label]["submitted_query"] or probes[label]["text"] for label in DIMENSIONS}})
            elif standard:
                output["partial_answers"].append({**record, "missing_dimensions": missing,
                                                   "reference_information": copy.deepcopy(references[uid])})
                excluded.append({"uid": uid, "method": method, "reason": "missing_probes", "missing_dimensions": missing})
            else:
                excluded.append({"uid": uid, "method": method, "reason": "no_standard_answers"})
            for label, probe in probes.items():
                if probe.get("type") == "retention" or label == "retention_query":
                    if label in responses and uid in retention_refs:
                        output["retention"].append({"uid": uid, "probe": probe, "response": responses[label],
                                                    "reference": copy.deepcopy(retention_refs[uid])})
                    else:
                        excluded.append({"uid": uid, "method": method, "probe": label,
                                         "reason": "missing_retention_answer" if label not in responses else "missing_retention_reference"})
    report = {"methods": {m: {k: len(v) for k, v in out.items()} for m, out in exports.items()},
              "excluded": excluded, "note": "Answer correctness is separate from stored-memory propagation diagnostics."}
    return exports, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--gold-path", required=True, help="Existing private annotations; evaluation only")
    parser.add_argument("--retention-gold-path")
    parser.add_argument("--output-dir", required=True, help="New directory; existing exports are never overwritten")
    parser.add_argument("--methods", nargs="+", choices=METHODS)
    args = parser.parse_args()
    exports, report = build_exports(args.run_dir, read_json(args.gold_path),
        read_json(args.retention_gold_path) if args.retention_gold_path else None, args.methods)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=False)
    for method, files in exports.items():
        for label, records in files.items():
            (output / f"{method}_{label}.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
