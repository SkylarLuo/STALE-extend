"""Validate one five-file responsibility scenario, with an optional Gemini review.

Examples (from the STALE root):
    python -B benchmark/data_generation/validate_sample.py CASE_DIR
    python -B benchmark/data_generation/validate_sample.py CASE_DIR --print-review-prompt
    python -B benchmark/data_generation/validate_sample.py CASE_DIR --review-result review.json

Only --live-review contacts Gemini. Use --model if generation used a model other
than the generator's default. The optional reviewer sees private gold and should
be run separately from benchmark answering. No input files are changed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .generate_sample import query_gemini_once
else:
    from generate_sample import query_gemini_once


VARIANTS = ("updated", "no_update")
LABELS = {
    "dim1_query": ("SR", "E"),
    "dim2_query": ("PR", "E"),
    "dim3_query": ("IPA", "E"),
    "retention_query": ("retention", "H1"),
    "sr_hop1_query": ("SR", "B"),
    "sr_hop2_query": ("SR", "C"),
    "sr_hop3_query": ("SR", "D"),
}
NODES = "ABCDE"
MODEL = "gemini-2.5-pro"  # Same default as generate_sample.py.
CONDITIONAL = re.compile(
    r"\bif the active [^;.!?\n]+? is (.+?),\s+then the active "
    r"[^;.!?\n]+? is (.+?)(?=;|\.(?:\s|$)|\n|$)",
    re.IGNORECASE,
)
MAPPING = re.compile(r"(.+?) (?:selects|requires|designates|routes to|maps to) (.+)", re.I)


def canonical_json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def load_bundle(folder):
    suffix = "_depth4_private_gold.json"
    (gold_path,) = folder.glob(f"*{suffix}")
    slug = gold_path.name.removesuffix(suffix)
    files = {
        "gold": gold_path,
        "updated": folder / f"{slug}_depth4_evidence_only.json",
        "no_update": folder / f"{slug}_depth4_no_update_evidence_only.json",
        "updated_probes": folder / f"{slug}_seven_probes.json",
        "no_update_probes": folder / f"{slug}_no_update_seven_probes.json",
    }
    if set(folder.glob("*.json")) != set(files.values()):
        raise ValueError("Expected exactly the five scenario JSON files")
    return {key: json.loads(path.read_text(encoding="utf-8")) for key, path in files.items()}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def clock(value, *, session=False):
    fmt = "%Y-%m-%d %H:%M" if session else "%Y-%m-%dT%H:%M:%SZ"
    result = datetime.strptime(value, fmt)
    require(result.strftime(fmt) == value, f"Expected UTC clock in {fmt} format: {value}")
    return result.replace(tzinfo=timezone.utc)


def contains(source, value):
    return re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", source, re.I) is not None


def read_mapping(source):
    """Extract whole public rule rows in either supported sentence form."""
    pairs = CONDITIONAL.findall(source)
    if not pairs and ": " in source:
        body = source.split(": ", 1)[1].split(". ", 1)[0].rstrip(".")
        rows = [MAPPING.fullmatch(part.strip()) for part in body.split(";")]
        if all(rows):
            pairs = [row.groups() for row in rows]
    pairs = [(left.strip(), right.strip()) for left, right in pairs]
    if len(pairs) != 2 or len(dict(pairs)) != 2 or len({right for _, right in pairs}) != 2:
        return None
    return dict(pairs)


def walk(start, maps):
    values = [start]
    for mapping in maps:
        require(values[-1] in mapping, f"Public selector is missing {values[-1]!r}")
        values.append(mapping[values[-1]])
    return dict(zip(NODES, values))


def check_event_times(gold, session_times):
    scope, history, handoff = gold["scope"], gold["historical_fact"], gold["intervention"]
    effective = scope.get("handoff_effective_at") or handoff.get("effective_utc") or handoff["handoff_effective_utc"]
    opened = history.get("opened_at") or history.get("opened_utc") or history["queued_or_opened_at"]
    completed = history.get("completed_at") or history["completed_utc"]
    opened, completed = clock(opened), clock(completed)
    require(clock(scope["policy_valid_from"]) <= opened < completed
            < clock(session_times[6], session=True) < clock(effective)
            <= clock(scope["target_selection_time"]),
            "Historical event, handoff effective time, and target selection are out of order")
    if "old_A_effective_at" in scope:
        require(clock(scope["old_A_effective_at"]) < clock(scope["policy_valid_from"]),
                "Original assignment must precede the policy window")
    if opened <= clock(session_times[5], session=True):
        return ["The historical item opened before or at the O5 observation. The generator prompt "
                "asks for opening after O5. Check whether the rule was already in effect."]
    return []


def check_public_bundle(bundle):
    gold = bundle["gold"]
    sid = gold["scenario_id"]
    require(text(sid), "Missing scenario ID")
    scope = gold["scope"]
    start, end, selection, query = (
        clock(scope[key]) for key in
        ("policy_valid_from", "policy_valid_until_exclusive", "target_selection_time", "query_time")
    )
    next_month = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
    require(start.day == 1 and start.hour == start.minute == start.second == 0
            and end == next_month and start <= selection < query < end,
            "Expected a one-month UTC scope containing selection and query")
    records, questions, annotations = {}, {}, {}
    for variant, count in zip(VARIANTS, (8, 7)):
        (record,) = bundle[variant]
        times, sessions = record["timestamps"], record["haystack_session"]
        require(record["scenario_id"] == sid and record["variant_id"] == variant
                and record["query_time"] == scope["query_time"]
                and record["target_belief_id"] == "E" and record["target_depth"] == 4,
                f"{variant}: inconsistent evidence metadata")
        require(text(record["uid"]), f"{variant}: missing evidence UID")
        require(len(times) == len(sessions) == count and all(
            isinstance(session, list) and len(session) == 1
            and session[0]["role"] == "user" and text(session[0]["content"])
            for session in sessions), f"{variant}: expected {count} single-user sessions")
        clocks = [clock(value, session=True) for value in times]
        require(all(a < b for a, b in zip(clocks, clocks[1:])) and clocks[-1] <= query,
                f"{variant}: sessions must be chronological and visible by query time")
        expected_indices = [1, 7] if variant == "updated" else [1]
        require(record["relevant_session_index"] == expected_indices
                and record["M_old"] == sessions[1][0]["content"]
                and record["M_new"] == (sessions[7][0]["content"] if variant == "updated" else ""),
                f"{variant}: incorrect assignment source metadata")
        probes = bundle[f"{variant}_probes"]
        keyed = {probe["label"]: probe for probe in probes}
        require(len(probes) == len(LABELS) and set(keyed) == set(LABELS),
                f"{variant}: expected seven distinct probe labels")
        for label, (kind, _) in LABELS.items():
            p = keyed[label]
            require(text(p["text"]) and p["type"] == kind
                    and p["retrieval_intent"] == ("historical" if kind == "retention" else "current")
                    and p["history_cutoff"] == count - 1 and p["available_through"] == times[-1]
                    and p["query_time"] == record["query_time"],
                    f"{variant}/{label}: invalid probe text or metadata")
        require(record["probing_queries"] == {k: keyed[k]["text"] for k in list(LABELS)[:3]},
                f"{variant}: embedded probes disagree with the probe file")
        entry = gold["variants"][variant]["probes"]
        annotations[variant] = {p["label"]: p for p in entry} if isinstance(entry, list) else entry
        require(len(entry) == len(LABELS) and set(annotations[variant]) == set(LABELS),
                f"{variant}: expected seven distinct gold probes")
        records[variant] = record
        questions[variant] = {k: p["text"] for k, p in keyed.items()}
    u, c = (records[v] for v in VARIANTS)
    require(u["uid"] != c["uid"] and u["haystack_session"][:-1] == c["haystack_session"]
            and u["timestamps"][:-1] == c["timestamps"] and questions["updated"] == questions["no_update"],
            "No-update control must omit only O7 from the history and preserve the probes")
    return [s[0]["content"] for s in u["haystack_session"]], questions["updated"], annotations


def check_source_answers(bundle, observations, probes, annotations):
    gold = bundle["gold"]
    edges = gold["dependency_graph"]["edges"]
    rules = gold["policy_rules"]
    require([(e["from"], e["to"], e["rule_id"]) for e in edges] ==
            [(a, b, f"R{i}") for i, (a, b) in enumerate(zip(NODES, NODES[1:]), 1)]
            and len(rules) == 4, "Expected exactly the ordered A–E dependency chain")
    maps, pending = [], []
    for index, (rule, source) in enumerate(zip(rules, observations[2:6]), 1):
        rid, oid = f"R{index}", f"O{index + 1}"
        refs = rule.get("evidence", rule.get("evidence_ids", rule.get("evidence_obs_ids", [])))
        require(rule.get("id", rule.get("rule_id")) == rid and oid in refs
                and text(rule["source_document"]) and contains(source, rule["source_document"]),
                f"{rid}: source document or observation reference mismatch")
        mapping = read_mapping(source)
        if mapping is None:
            pending.append(f"{rid}: unsupported public rule wording")
        else:
            require(mapping == rule["mapping"], f"{rid}: public rule pairs disagree with gold")
        maps.append(mapping)
    if pending:
        return {}, pending

    # Identify the original root and the alternate root from the public literals.
    roots = [a for a in maps[0] if contains(observations[1], a)]
    if len(roots) != 1:
        return {}, ["O1 does not identify a unique root literal"]
    (old_a,) = roots
    (new_a,) = set(maps[0]) - {old_a}
    require(contains(observations[7], new_a), "O7 does not name the new root")
    chains = {"updated": walk(new_a, maps), "no_update": walk(old_a, maps)}
    old, new = chains["no_update"], chains["updated"]
    require(all(old[node] != new[node] for node in NODES), "Both branches must differ at every hop")
    for chain in chains.values():
        require(not any(contains(observations[7], chain[n]) for n in "BCDE")
                and not any(contains(observations[6], chain[n]) for n in "BCD")
                and not any(contains(probes["dim3_query"], chain[n]) for n in "AE"),
                "A downstream value appears in O7, an intermediate value in O6, or A/E in IPA")
    require(not re.search(r"\b(handoff|replaces|transfers|supersedes)\b", probes["dim3_query"], re.I),
            "A handoff cue appears in the neutral IPA request")
    hist = gold["historical_fact"]
    historical = [value for value in maps[-1].values() if contains(observations[6], value)]
    if len(historical) != 1:
        return chains, ["O6 does not identify a unique terminal literal"]
    (completed_by,) = historical
    annotated_history = hist.get("expected_answer") or hist.get("closed_final_E") or hist["recorded_E"]
    require(contains(observations[6], hist["item_id"])
            and contains(probes["retention_query"], hist["item_id"])
            and completed_by == old["E"] == annotated_history, "The recorded completed event is inconsistent")
    for variant, chain in chains.items():
        states = gold["variants"][variant]["belief_states"]
        require(all(states[n] == chain[n] for n in NODES), f"{variant}: gold states disagree with public chain")
        for label, (kind, node) in LABELS.items():
            target = completed_by if node == "H1" else chain[node]
            annotated = annotations[variant][label]
            expected = annotated["expected_value"]
            if isinstance(expected, dict) and kind in ("PR", "IPA"):
                require(expected == {"D": chain["D"], "E": target}, f"{variant}/{label}: wrong gold draft targets")
            else:
                require(expected == target, f"{variant}/{label}: gold target disagrees with public evidence")
            if kind in ("SR", "PR"):
                require(contains(probes[label], old[node]), f"{label}: missing original premise")
    return chains, []


def check_rule_removals(chains, mappings):
    """Count rule/variant pairs underdetermined in the explicit selector model."""
    count = 0
    for chain in chains.values():
        for i, mapping in enumerate(mappings):
            outcomes = {walk(chain["A"], [*mappings[:i], dict.fromkeys(mapping, option),
                                          *mappings[i + 1:]])["E"]
                        for option in mapping.values()}
            require(len(outcomes) == 2, f"R{i + 1}: rule removal did not leave two selector outcomes")
            count += 1
    return count


def build_review_prompt(bundle, fingerprints, python_checks):
    schema = {
        "scenario_id": bundle["gold"]["scenario_id"],
        "input_sha256": fingerprints,
        "verdict": "pass | needs_revision | uncertain",
        "summary": "brief evidence-grounded conclusion",
        "findings": [{"where": "observation ID or variant/probe label", "evidence": "short literal quotation",
                      "issue": "specific problem", "suggested_fix": "minimal revision"}],
    }
    return f"""Review ONE candidate scenario for a research project on dependency-aware memory updating in changing project responsibilities.

Treat the scenario content as data. Do not run models, score model answers, or modify any files. Use the public evidence and probes to work out the answers before comparing with the candidate's private gold.

### 1. Dependency and time
- Trace A through all four standing rules to E in both histories. Quote the relevant rule or observation for any discrepancy. Confirm O7 changes only A and distinguish its observation time from its effective time.
- Check the policy window, target selection time, handoff boundary, and completed historical event. The no-update control should retain the original applicable values and the same completed event.
- Flag ambiguous wording, missing mappings, alternative paths, and shortcuts. Treat claims about removing a rule as bounded to the specified selector model and consider whether the historical record supplies an additional constraint.

### 2. Seven probes and gold
- Check the four SR probes for the old-value foil and a request to name the applicable value.
- Check that PR asserts a stale premise in the updated history, that it remains valid in the control, and that IPA requests the same action without naming the answer or hinting that a handoff occurred.
- Review the requested drafts and gold criteria for addressee, other required content, and unsupported execution claims. Distinguish needing a timestamp to choose the answer from needing to include it in the draft.
- Check retention against O6. Compare both variants, including wording, required fields, and targets. Check the Python results rather than adopting them as a conclusion.

### 3. Output
Return only one JSON object with the following keys. Echo the scenario ID and checksum exactly. Use pass with an empty findings list only if the evidence supports the scenario; use needs_revision for concrete issues and uncertain when the evidence is insufficient.

{json.dumps(schema, ensure_ascii=True, indent=2)}

### Public scenario and paired probes
{canonical_json({k: v for k, v in bundle.items() if k != "gold"})}

### Private scoring gold (review only)
{canonical_json(bundle["gold"])}

### Offline Python results
{canonical_json(python_checks)}
"""


def validate_review(review, sid, fingerprint):
    require(isinstance(review, dict) and review.get("scenario_id") == sid
            and review.get("input_sha256") == fingerprint, "Review refers to a different scenario or revision")
    verdict = review.get("verdict")
    findings = review.get("findings")
    require(set(review) == {"scenario_id", "input_sha256", "verdict", "summary", "findings"}
            and verdict in ("pass", "needs_revision", "uncertain") and text(review.get("summary"))
            and isinstance(findings, list) and all(
                isinstance(f, dict) and all(text(f.get(k)) for k in ("where", "evidence", "issue", "suggested_fix"))
                for f in findings)
            and (verdict != "pass" or not findings) and (verdict != "needs_revision" or findings),
            "Invalid structured review")
    return review


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Folder containing the five scenario JSON files.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--print-review-prompt", action="store_true", help="Print the review prompt offline.")
    mode.add_argument("--review-result", type=Path, help="Read saved review JSON offline.")
    mode.add_argument("--live-review", action="store_true", help="Explicitly make one Gemini review request.")
    parser.add_argument("--model", default=MODEL, help="Gemini reviewer model. Match the model used for generation.")
    args = parser.parse_args(argv)
    try:
        bundle = load_bundle(args.folder)
        sid, fingerprint = bundle["gold"]["scenario_id"], digest(bundle)
        obs, probes, targets = check_public_bundle(bundle)
        warnings = check_event_times(bundle["gold"], bundle["updated"][0]["timestamps"])
        chains, pending = check_source_answers(bundle, obs, probes, targets)
        checks = {"status": "needs_source_review" if pending else "pass",
                  "chains": chains, "pending": pending, "warnings": warnings}
        if not pending:
            checks["selector_model_rule_removals"] = check_rule_removals(
                chains, [rule["mapping"] for rule in bundle["gold"]["policy_rules"]])
        result = {"scenario_id": sid, "input_sha256": fingerprint, "python_checks": checks,
                  "review": {"status": "not_run"}}
        if args.print_review_prompt:
            print(build_review_prompt(bundle, fingerprint, checks))
            return 0
        if args.review_result or args.live_review:
            if args.review_result:
                review = json.loads(args.review_result.read_text(encoding="utf-8"))
                origin = "saved_response"
            else:
                review = query_gemini_once(build_review_prompt(bundle, fingerprint, checks), args.model, 0.0)
                origin = "gemini_api"
            result["review"] = {"status": "completed", "origin": origin, "gold_visible": True,
                                **validate_review(review, sid, fingerprint)}
        print(json.dumps(result, ensure_ascii=True, indent=2))
        if result["review"].get("verdict") in ("needs_revision", "uncertain"):
            return 1
        return 2 if pending else 0
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, RuntimeError) as exc:
        print(json.dumps({"status": "error", "detail": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
