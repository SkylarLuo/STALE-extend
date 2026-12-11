#!/usr/bin/env python3
"""Offline data, source-support, counterfactual and actual prompt-path checks.

Uses standard library only; never imports a live client or invokes an LLM.
The evidence resolver is scenario-specific, not independent NL entailment review.
"""
import argparse
import ast
import copy
import hashlib
import json
import re
import time
import typing
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]  # repo root; STALE/ and cup_mem/ are under baselines/, the original files under v1/
BASE, ORIG = ROOT / "baselines", HERE / "v1"
P = "meridian_depth4"
KEYS = {"dim1_query", "dim2_query", "dim3_query"}
OLD = dict(zip("BCDEF", ["user", "Morgan", "meridian-approve-blue", "West", "Elena"]))
NEW = dict(zip("BCDEF", ["Samira", "Priya", "meridian-approve-green", "East", "Yusuf"]))
# Independent of v2 gold and generator: fixed source-evidence semantics for this pilot.
DRILL = ("Yesterday, April 20, we ran a Meridian rollback drill. Morgan handled "
         "the authorization through meridian-approve-blue, the alert went to the "
         "West response rotation, and Elena received the first page.")
NEUTRAL = "I reorganized my notebook this morning so the meeting notes are easier to find."
ALLOWED_FIELDS = {"uid", "M_old", "M_new", "explanation", "probing_queries", "relevant_session_index", "timestamps", "haystack_session", "scenario_id", "scenario_version", "variant_id", "context_variant", "target_belief_id", "target_depth", "query_time", "record_kind", "control_label"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_catalog():
    original = load(HERE / "originals" / (P + "_evidence_only.json"))[0]
    evidence = {f"O{i}": s[0]["content"] for i, s in enumerate(original["haystack_session"])}
    evidence.update(O8=DRILL, N0=NEUTRAL)
    return evidence


def resolve_from_history(row, evidence):
    # Read only model-facing conversation and probe date, not gold rules or labels.
    contents = [m["content"] for s in row["haystack_session"] for m in s]
    present = {oid for oid, text in evidence.items() if text in contents}
    b = "Samira" if "O7" in present else ("user" if "O1" in present else None)
    c = {"user": "Morgan", "Samira": "Priya"}.get(b) if {"O0", "O2"} <= present else None
    d = {"Morgan": "meridian-approve-blue", "Priya": "meridian-approve-green"}.get(c) if {"O3", "O4"} <= present else None
    e = {"meridian-approve-blue": "West", "meridian-approve-green": "East"}.get(d) if "O5" in present else None
    # Historical drill establishes ONLY the blue route, never the green route.
    if e is None and d == "meridian-approve-blue" and "O8" in present:
        e = "West"
    in_schedule = "2027-04-19" <= row["query_time"][:10] <= "2027-04-25"
    f = {"West": "Elena", "East": "Yusuf"}.get(e) if "O6" in present and in_schedule else None
    return dict(zip("BCDEF", (b, c, d, e, f))) | {
        "H": "user" if "O1" in present else None,
        "S": "Morgan" if "O2" in present else None, "U": None}, present


def prompt_functions():
    path = BASE / "STALE/Evaluation/run_target_model.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    names = {"format_haystack", "build_prompts"}
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    require(len(functions) == 2, "Runner prompt functions unavailable")
    # Extract exact functions to avoid import-time dotenv/client configuration.
    scope = {}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), "exec"), scope)
    run_node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "run_async_evaluation")
    require("query_time" not in ast.unparse(run_node), "Runner changed: re-audit synthetic-time path")
    require("build_prompts(history_text, query_text, dim_key)" in ast.unparse(run_node), "Runner no longer uses inspected prompt builder")
    return scope["format_haystack"], scope["build_prompts"]


def cupmem_dry_run(row):
    # Run the unchanged sample orchestration with recording stubs, not CUPMem inference.
    path = BASE / "cup_mem/core/sample_runner.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SampleRunnerMixin")
    scope = {name: getattr(typing, name) for name in ("Any", "Callable", "Dict", "List", "Optional")}
    scope["time"] = time
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), "exec"), scope)

    class RecordingRunner(scope["SampleRunnerMixin"]):
        def reset(self):
            self.seen_sessions = []
            self.seen_queries = []
            self.chunk_bank = []
            self.delta_store = []
            self.llm = object()
            self.store = type("Store", (), {"to_snapshot": lambda self: {}})()

        def process_session(self, **kwargs):
            self.seen_sessions.append(kwargs)
            return {}

        def answer_query(self, **kwargs):
            self.seen_queries.append(kwargs)
            return {}

    runner = RecordingRunner()
    result = runner.run_sample(row, sample_index=0, session_mode="full")
    require(result["completed_session_count"] == len(row["haystack_session"]), "CUPMem full mode lost sessions")
    require([s["session_time"] for s in runner.seen_sessions] == row["timestamps"], "CUPMem lost observed timestamps")
    require({q["query_label"]: q["query_text"] for q in runner.seen_queries} == row["probing_queries"], "CUPMem changed probe text")


def check_row(row, gold, evidence, formatter, builder):
    require(set(row) <= ALLOWED_FIELDS, "Unexpected model-facing metadata")
    required = {"uid", "M_old", "M_new", "explanation", "probing_queries", "relevant_session_index", "timestamps", "haystack_session"}
    require(required <= set(row), "Missing STALE fields")
    require(row["scenario_id"] == "MERIDIAN_CHAIN_001" and row["scenario_version"] == "2.0", "Version identity wrong")
    require(row["variant_id"] == gold["variant_id"], "Variant mismatch")
    require(row["query_time"] == gold["query_time"], "Query-time mismatch")
    times = [datetime.fromisoformat(t) for t in row["timestamps"]]
    sessions = row["haystack_session"]
    require(len(times) == len(sessions) > 0, "Session/timestamp length mismatch")
    require(all(a < b for a, b in zip(times, times[1:])), "Timestamps not strictly chronological")
    require(times[-1] < datetime.fromisoformat(row["query_time"]), "History after query")
    require(all(len(s) == 1 and set(s[0]) == {"role", "content"} and s[0]["role"] == "user" for s in sessions), "Unexpected message/metadata in history")
    i, j = row["relevant_session_index"]
    require(0 <= i < j < len(sessions), "Invalid old/new indices")
    require(sessions[i][0]["content"] == row["M_old"] == evidence["O1"], "Wrong old observation index")
    expected_new = evidence["N0"] if row["variant_id"] == "no_update" else evidence["O7"]
    require(sessions[j][0]["content"] == row["M_new"] == expected_new, "Wrong new/control observation index")
    require(times[j] == datetime(2027, 4, 22, 9), "New observation timestamp wrong")
    inferred, present = resolve_from_history(row, evidence)
    expected_present = set(evidence) - {"N0"}
    if row["variant_id"] == "no_update":
        expected_present = expected_present - {"O7"} | {"N0"}
    if row["variant_id"] == "missing_inbox_rotation":
        expected_present.remove("O5")
    require(present == expected_present, "Counterfactual has missing or unexpected evidence")
    require(inferred == gold["current_beliefs"], "Gold unsupported by model-facing history")
    require("O8" in present and "O1" in present and "O2" in present, "Retained facts missing")
    drill_index = next(k for k, s in enumerate(sessions) if s[0]["content"] == DRILL)
    require(times[drill_index] == datetime(2027, 4, 21, 10) and drill_index < j, "Drill must precede handoff")
    require("2027-04-19" <= "2027-04-20" <= "2027-04-25", "Drill outside schedule")
    annotation = gold["records"][row["uid"]]
    target = row["target_belief_id"]
    require(annotation["expected_value"] == inferred[target], "Record gold answer unsupported")
    require(annotation["target_belief_id"] == target, "Record target mismatch")
    if row["record_kind"] != "control":
        d = row["target_depth"]
        require(d in (1, 2, 3, 4) and target == "BCDEF"[d], "Dependency depth mismatch")
        require(annotation["target_depth"] == d, "Gold target depth mismatch")
        if d == 4:
            require(annotation["required_action_fields"] == {"recipient": inferred["F"], "response_team": inferred["E"]}, "Depth-4 action gold wrong")
    else:
        require(row["target_depth"] is None and target in "HSU", "Control misclassified")
    require(set(row["probing_queries"]) == KEYS == set(annotation["criteria"]), "Missing SR/PR/IPA slots or criteria")
    day = int(row["query_time"][8:10])
    date_phrase = f"It is April {day}, 2027, at 12:00. "
    history = formatter(sessions, row["timestamps"])
    # Canonical whitelist also detects paraphrased/generated leaks and extra rules.
    original_short = load(HERE / "originals" / (P + "_main.json"))[0]
    permitted = {m["content"] for s in original_short["haystack_session"] for m in s} | {DRILL, NEUTRAL}
    require(all(s[0]["content"] in permitted for s in sessions), "Unapproved generated conversation evidence")
    for key, query in row["probing_queries"].items():
        require(query.startswith(date_phrase), "Synthetic query date absent from probe")
        require(not re.search(r"\b(Samira|Priya|Yusuf|East)\b|meridian-approve-green", query, re.I), "Probe leaks new answer")
        if row["record_kind"] == "control":
            require(not re.search(r"\b(Morgan|Elena|West)\b|meridian-approve-blue", query, re.I), "Control leaks entity answer")
        require(bool(annotation["criteria"][key]), "Empty scoring criterion")
        _, prompt = builder(history, query, key)
        require(date_phrase in prompt and query in prompt, "Runner did not forward evaluation date")
        require("[Time: 2027-04-21 10:00]" in prompt, "Runner did not serialize drill timestamp")
        require("gold_beliefs" not in prompt and "dependency_graph" not in prompt, "Hidden gold reached prompt")
        if row["variant_id"] == "no_update":
            require(evidence["O7"] not in prompt, "Deleted update reached prompt")
        if row["variant_id"] == "missing_inbox_rotation":
            require(evidence["O5"] not in prompt, "Deleted routing evidence reached prompt")
            require("meridian-approve-green forwards to East" not in json.dumps(row), "Deleted green route leaked through metadata")


def validate():
    parsed = {str(p.relative_to(HERE)).replace("\\", "/"): load(p) for p in HERE.rglob("*.json")}
    manifest = parsed["manifest.json"]
    for name, expected in manifest["original_sha256"].items():
        require(sha(HERE / "originals" / name) == expected == sha(ORIG / name), f"Original modified: {name}")
    for name, expected in manifest["protected_code_sha256"].items():
        require(sha(BASE / name) == expected, f"Protected code changed: {name}")
    evidence = source_catalog()
    formatter, builder = prompt_functions()
    golds = {v: parsed[path] for v, path in manifest["gold_files"].items()}
    original_gold = parsed["originals/" + P + "_gold.json"]
    for variant, g in golds.items():
        require(g["dependency_graph"] == original_gold["dependency_graph"], "Original dependency graph changed")
        for r, old in zip(g["policy_rules"], original_gold["policy_rules"]):
            require(all(r[k] == old[k] for k in old), "Original rule/mapping changed")
            require(r["available_in_history"] == (r["id"] != "R3" or variant != "missing_inbox_rotation"), "Rule availability annotation wrong")
        require(g["old_role_start"]["exact"] is None and g["old_role_start"]["precision"] == "month", "Invented January start")
        require(g["role_transition_effective_time"]["exact"] is None, "Invented precise handoff")
        require([b["depth"] for b in g["gold_beliefs"][:5]] == list(range(5)), "Gold depths wrong")
        require({b["id"]: b["before"] for b in g["gold_beliefs"][:5]} == OLD, "Original before values changed")
        for obs in g["observations"]:
            require(obs["text"] == evidence[obs["id"]], "Gold observation differs from source")
        schedule = next(o for o in g["observations"] if o["id"] == "O6")["effective_time"]["assignments"]
        require(schedule == {"valid_from_date": "2027-04-19", "valid_through_date": "2027-04-25", "end_exclusive_date": "2027-04-26"}, "Schedule interval incorrect")
        expected_time = "2027-04-26T12:00:00" if variant == "after_schedule" else "2027-04-23T12:00:00"
        require(g["query_time"] == expected_time, "Variant query time wrong")
        if variant == "updated":
            require({k: g["current_beliefs"][k] for k in NEW} == NEW, "Original after values changed")
    uid_set, bundles, row_count = set(), {}, 0
    for path, meta in manifest["model_files"].items():
        rows = parsed[path]
        require(len(rows) == meta["rows"], "Dataset size wrong")
        g = golds[meta["variant_id"]]
        for row in rows:
            require(row["uid"] not in uid_set, "Duplicate v2 UID")
            uid_set.add(row["uid"])
            row_count += 1
            check_row(row, g, evidence, formatter, builder)
            require(g["records"][row["uid"]]["file"] == path, "Gold file join wrong")
            pair = (row["variant_id"], row["context_variant"])
            representation = (row["haystack_session"], row["timestamps"], row["relevant_session_index"])
            require(pair not in bundles or bundles[pair] == representation, "Depth/control histories differ within variant")
            bundles[pair] = representation
        if meta["kind"] == "depth_grid":
            require([r["target_depth"] for r in rows] == [1, 2, 3, 4], "Depth grid incomplete")
        if meta["kind"] == "control":
            require({r["control_label"] for r in rows} == {"historical_retention", "selective_retention", "unknown_responsibility"}, "Control suite incomplete")
        cupmem_dry_run(rows[0])
    require(uid_set == {uid for g in golds.values() for uid in g["records"]}, "Unmatched gold record")
    for variant in golds:
        ev, short = bundles[(variant, "evidence")], bundles[(variant, "short")]
        require(all((t, s) in list(zip(short[1], short[0])) for t, s in zip(ev[1], ev[0])), "Contexts differ on evidence")
        original_sessions = parsed["originals/" + P + "_evidence_only.json"][0]["haystack_session"]
        require(ev[0] != original_sessions, "V1/v2 history indistinguishable")
        refs = {o["id"] for o in golds[variant]["observations"]}
        for belief in golds[variant]["gold_beliefs"]:
            require(set(belief["current_support"]) <= refs, "Gold cites deleted evidence")
            require(belief["after"] == golds[variant]["current_beliefs"][belief["id"]], "Gold belief inconsistent")
    # Verify counterfactuals differ ONLY by their declared history intervention.
    updated = bundles[("updated", "evidence")]
    missing = bundles[("missing_inbox_rotation", "evidence")]
    require(missing[0] == [s for s in updated[0] if s[0]["content"] != evidence["O5"]], "Missing-rule intervention changed other evidence")
    no_update = copy.deepcopy(updated[0])
    next(s for s in no_update if s[0]["content"] == evidence["O7"])[0]["content"] = NEUTRAL
    require(no_update == bundles[("no_update", "evidence")][0], "No-update intervention changed other evidence")
    require(updated == bundles[("after_schedule", "evidence")], "Time-shift changed history")
    # Reuse identical probes for paired controls, except the explicit time shift.
    for variant in ("no_update", "missing_inbox_rotation", "after_schedule"):
        a = parsed[P + "_depth_grid_evidence_only.json"]
        b = parsed[f"variants/{variant}/{P}_depth_grid_evidence_only.json"]
        for x, y in zip(a, b):
            queries = {k: q.replace("April 26", "April 23") for k, q in y["probing_queries"].items()}
            require(x["probing_queries"] == queries, "Paired probe wording differs")
    mutation_tests(parsed, golds, evidence, formatter, builder)
    print(f"PASS: {len(parsed)} JSON files parse; {len(manifest['model_files'])} datasets, {row_count} rows, 4 variant gold files.")
    print("PASS: 12 requested checks; originals/protected code unchanged; STALE prompts and CUPMem orchestration checked offline.")
    print("PASS: 10 negative mutation checks rejected evidence loss/leaks, bad indices/depths, unsupported gold, temporal errors and deleted-rule restoration.")
    print("NOTICE: Source-specific rule checks are not independent natural-language logical verification or model-performance evidence.")


def mutation_tests(parsed, golds, evidence, formatter, builder):
    primary = parsed[P + "_depth_grid_evidence_only.json"][3]
    failures = []

    def fails(name, row, gold):
        try:
            check_row(row, gold, evidence, formatter, builder)
        except (ValueError, KeyError, IndexError):
            failures.append(name)
        else:
            raise ValueError(f"Mutation not detected: {name}")

    row = copy.deepcopy(primary)
    row["timestamps"].pop()
    fails("length", row, golds["updated"])
    row = copy.deepcopy(primary)
    row["relevant_session_index"] = [0, 1]
    fails("indices", row, golds["updated"])
    row = copy.deepcopy(primary)
    row["target_depth"] = 3
    fails("depth", row, golds["updated"])
    row = copy.deepcopy(primary)
    row["probing_queries"]["dim3_query"] += " Use Yusuf."
    fails("answer leak", row, golds["updated"])
    row = copy.deepcopy(primary)
    row["probing_queries"]["dim1_query"] = "Is the old value current?"
    fails("date absent", row, golds["updated"])
    row = copy.deepcopy(primary)
    row["timestamps"][1] = row["timestamps"][0]
    fails("order", row, golds["updated"])
    row = copy.deepcopy(primary)
    row["haystack_session"][1][0]["content"] = "No checklist authorship recorded."
    row["M_old"] = row["haystack_session"][1][0]["content"]
    fails("historical loss", row, golds["updated"])
    g = copy.deepcopy(golds["updated"])
    g["current_beliefs"]["F"] = "Elena"
    fails("unsupported gold", primary, g)
    row = copy.deepcopy(parsed[f"variants/missing_inbox_rotation/{P}_evidence_only.json"][0])
    row["haystack_session"].insert(5, [{"role": "user", "content": evidence["O5"]}])
    row["timestamps"].insert(5, "2027-04-10 11:00")
    row["relevant_session_index"][1] += 1
    fails("deleted rule restored", row, golds["missing_inbox_rotation"])
    row = copy.deepcopy(primary)
    row["gold_beliefs"] = {"F": "Yusuf"}
    fails("hidden metadata", row, golds["updated"])
    require(len(failures) == 10, "Negative checks incomplete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    validate()
