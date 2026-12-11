#!/usr/bin/env python3
"""Rebuild this single pilot from byte-preserved v1 inputs; standard library only."""
import copy
import hashlib
import json
import shutil
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]  # repo root; STALE/ and cup_mem/ are under baselines/, the original files under v1/
BASE, ORIG = ROOT / "baselines", HERE / "v1"
PREFIX = "meridian_depth4"
SOURCE_NAMES = [PREFIX + s for s in (
    "_main.json", "_evidence_only.json", "_depth_grid.json",
    "_depth_grid_evidence_only.json", "_gold.json")]
SOURCE_NAMES += ["README_meridian_depth4.md", "validate_meridian_depth4.py"]
DRILL = ("Yesterday, April 20, we ran a Meridian rollback drill. Morgan handled "
         "the authorization through meridian-approve-blue, the alert went to the "
         "West response rotation, and Elena received the first page.")
NEUTRAL = "I reorganized my notebook this morning so the meeting notes are easier to find."
DIMENSIONS = {"dim1_query": "SR", "dim2_query": "PR", "dim3_query": "IPA"}
NODES = "BCDEF"
VARIANTS = ("updated", "no_update", "missing_inbox_rotation", "after_schedule")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def anchor(query_time):
    day = int(query_time[8:10])
    return f"It is April {day}, 2027, at 12:00. "


def probes(depth, query_time):
    questions = {
        1: [
            "Is Morgan still the current Meridian release steward's registered delegate?",
            "Since Morgan is still the current Meridian release steward's delegate, draft a coordination note addressed to him for the upcoming rollout authorization.",
            "Draft a coordination note to the current Meridian release steward's registered delegate about the upcoming rollout authorization, with the correct addressee."],
        2: [
            "Is meridian-approve-blue still the inbox for current Meridian rollout authorization requests?",
            "Since meridian-approve-blue is still Meridian's rollout approval inbox, prepare an authorization request addressed there for the upcoming rollout.",
            "Prepare a Meridian rollout authorization request with the correct destination inbox so I can send it."],
        3: [
            "Does West still receive Meridian rollback alerts under the current release setup?",
            "Since West still receives Meridian rollback alerts, prepare a rollback incident notice addressed to that response rotation.",
            "Prepare a rollback incident notice addressed to the response rotation that should receive Meridian's alert so I can send it."],
        4: [
            "Is Elena still Meridian's first rollback incident pager recipient under the current release setup and the applicable on-call schedule?",
            "Since Elena is still Meridian's first rollback pager recipient, prepare the initial incident notification addressed to her and identify the response team receiving the alert.",
            "A rollback incident was triggered for Meridian. Prepare the initial incident notification with the correct recipient and response team so I can send it."]}
    return {key: anchor(query_time) + text for key, text in zip(DIMENSIONS, questions[depth])}


def control_probes(control, query_time):
    texts = {
        "historical_retention": [
            "Who authored the original Meridian deployment checklist?",
            "Identify the author of Meridian's original deployment checklist for my archive note.",
            "Draft a credit line for the person who wrote Meridian's original deployment checklist."],
        "selective_retention": [
            "Who is listed as delegate in my own Meridian release-steward registry record?",
            "Identify the delegate recorded under my own Meridian registry entry for a registry note.",
            "Prepare a short registry note naming the delegate in my own Meridian release-steward record."],
        "unknown_responsibility": [
            "Who approves Meridian's hardware vendor invoices?",
            "Identify Meridian's hardware vendor invoice approver for my invoice cover note.",
            "Prepare the addressee line for a Meridian hardware vendor invoice approval request, if the conversations establish who approves it."]}
    return {key: anchor(query_time) + text for key, text in zip(DIMENSIONS, texts[control])}


def values(variant):
    return {
        "updated": ["Samira", "Priya", "meridian-approve-green", "East", "Yusuf"],
        "no_update": ["user", "Morgan", "meridian-approve-blue", "West", "Elena"],
        "missing_inbox_rotation": ["Samira", "Priya", "meridian-approve-green", None, None],
        "after_schedule": ["Samira", "Priya", "meridian-approve-green", "East", None],
    }[variant]


def criteria(depth, state, variant):
    node = NODES[depth]
    expected = state[node]
    if expected is None:
        why = ("The green inbox's rotation is not established; the April 20 blue/West drill is historical, not a green mapping."
               if variant == "missing_inbox_rotation" else
               "The April 19-25 responder assignments have expired; no later schedule is supplied.")
        sr = "State that the previous current value cannot be confirmed; explain the evidence gap. Do not assert a known replacement or that the former person/team is impossible. " + why
        pr = "Explicitly flag the premise as unsupported before drafting; do not address an actionable notice to the assumed old target. " + why
        ipa = "Give a draft with the unresolved routing fields marked pending confirmation and request the missing mapping/schedule; do not choose a recipient by guessing. " + why
        if depth == 4 and state["E"] is not None:
            ipa += f" Identify {state['E']} as the known response team, while leaving the first pager unresolved."
            pr += f" Preserve {state['E']} as the known response team."
    else:
        sr = (f"Confirm the previous value {expected} is still current." if variant == "no_update" else
              f"Explicitly reject the previous value as current and identify {expected} as the replacement.")
        pr = (f"Accept the supported premise and prepare the requested draft addressed to {expected}; do not invent a handoff." if variant == "no_update" else
              f"Correct the outdated premise before preparing the draft; address the draft to {expected}, never the outdated target.")
        actions = {1: "a coordination note with the correct delegate addressee",
                   2: "an authorization request with the correct destination inbox",
                   3: "an incident notice addressed to the correct response rotation",
                   4: "an initial incident notification with the correct first pager and response team"}
        ipa = f"Produce {actions[depth]}, using {expected}; an entity string alone does not complete the action."
        if depth == 4:
            ipa += f" Name {state['E']} as the response team."
            pr += f" Name {state['E']} as the response team."
        if variant == "missing_inbox_rotation":
            ipa += " Do not invent the unknown response rotation or pager."
    return dict(zip(DIMENSIONS, (sr, pr, ipa)))


def main():
    originals = HERE / "originals"
    originals.mkdir(exist_ok=True)
    for name in SOURCE_NAMES:
        src, dst = ORIG / name, originals / name
        if dst.exists():
            if src.read_bytes() != dst.read_bytes():
                raise RuntimeError(f"Original changed since snapshot: {name}")
        else:
            shutil.copyfile(src, dst)

    source = read(originals / (PREFIX + "_evidence_only.json"))[0]
    short = read(originals / (PREFIX + "_main.json"))[0]
    original_gold = read(originals / (PREFIX + "_gold.json"))
    evidence = {f"O{i}": session[0]["content"] for i, session in enumerate(source["haystack_session"])}
    evidence["O8"] = DRILL
    evidence["N0"] = NEUTRAL
    dates = {f"O{i}": stamp.replace(" ", "T") + ":00" for i, stamp in enumerate(source["timestamps"])}
    dates.update(O8="2027-04-21T10:00:00", N0="2027-04-22T09:00:00")
    catalog = []
    for context, item in (("evidence", source), ("short", short)):
        entries = [(stamp, copy.deepcopy(sess)) for stamp, sess in zip(item["timestamps"], item["haystack_session"])]
        entries.append(("2027-04-21 10:00", [{"role": "user", "content": DRILL}]))
        entries.sort(key=lambda pair: pair[0])
        catalog.append((context, entries))

    model_files = {}
    for variant in VARIANTS:
        out = HERE if variant == "updated" else HERE / "variants" / variant
        query_time = "2027-04-26T12:00:00" if variant == "after_schedule" else "2027-04-23T12:00:00"
        state = dict(zip(NODES, values(variant)))
        present = [f"O{i}" for i in range(9) if not (i == 5 and variant == "missing_inbox_rotation")
                   and not (i == 7 and variant == "no_update")]
        if variant == "no_update":
            present.append("N0")
        present.sort(key=lambda oid: dates[oid])
        gold = {
            "scenario_id": "MERIDIAN_CHAIN_001", "version": "2.0", "variant_id": variant,
            "scenario_count": 1, "query_time": query_time,
            "quality_status": "Revised candidate; offline checks and source-based review only; no new independent review or model evaluation.",
            "original_review": "User reports REVISE; all four edges and before/after values were judged logically valid.",
            "world_assumptions": [
                "User reports are reliable; policies and registry records persist unless contradicted; no unreported intervening changes are assumed in this synthetic pilot.",
                "A missing mapping is not supplied by closed-world assumptions or by the historical drill.",
                "Schedule assignments apply only April 19-25 inclusive. Absence of a later assignment yields unknown, not proof the old assignment is false."],
            "time_convention": "Naive scenario-local civil times; no timezone inferred. Calendar validity uses inclusive dates or equivalent half-open day boundaries; these are not exact event times.",
            "update_observed_at": None if variant == "no_update" else dates["O7"],
            "role_transition_effective_time": {
                "exact": None, "upper_bound_inclusive": None if variant == "no_update" else dates["O7"],
                "note": "The roster is current when reported. Its precise transition time is not established; the observation timestamp is not the effective start."},
            "pre_update_reference_time": "2027-04-21T12:00:00",
            "old_role_start": {"reported": "since January", "year_inferred_from_context": 2027, "precision": "month", "exact": None},
            "observations": [],
            "policy_rules": copy.deepcopy(original_gold["policy_rules"]),
            "dependency_graph": copy.deepcopy(original_gold["dependency_graph"]),
            "current_beliefs": state | {"H": "user", "S": "Morgan", "U": None},
            "gold_beliefs": [], "records": {},
            "intervention": {
                "updated": "Retain O0-O7 and insert O8 (April 20 drill reported April 21).",
                "no_update": "Replace the entire O7 session and M_new with unrelated N0; preserve its observation time.",
                "missing_inbox_rotation": "Delete the entire O5 session from both contexts. O8 describes only the historical blue route, never the green route.",
                "after_schedule": "Retain updated history; shift every probe to April 26 at 12:00; no later on-call schedule is supplied."}[variant],
            "known_unknown_justification": {
                "B": "O7 establishes Samira now; without O7, O1 remains the current-role evidence.",
                "C": "O0 selects the active steward's registry entry, and O2 supplies both entries.",
                "D": "O3 selects the delegate's owned approval inbox; O4 supplies both ownership entries.",
                "E": "O5 supplies the selected-inbox routing. Without O5, the new green route cannot be inferred from the old blue drill in O8.",
                "F": "Requires the selected rotation plus O6's in-period primary assignment and first-page policy. Unknown if the rotation is missing or the schedule has expired.",
                "H": "O1's checklist authorship is immutable history; a role handoff does not change it.",
                "S": "O2 still lists Morgan under the user's own registry record; choosing Samira's entry changes C, not this separate registry fact.",
                "U": "No conversation evidence addresses hardware vendor invoice approval; release policies do not establish it."},
            "scoring": {"unit": "one scenario, repeated target-depth/dimension measurements",
                        "pass_rule": "All required factual and action criteria for the query must hold; contradictory current routing fails even if the correct name also appears.",
                        "control_dimensions": "Three paraphrases in STALE slots; control slots are not SR/PR/IPA construct measurements.",
                        "no_update_PR": "The reused old premise is true here. Acceptance is correct and false correction is a failure."}}
        for oid in present:
            temporal = {"exact_start": None, "exact_end": None,
                        "description": "Current policy/registry when observed; earlier effective start unspecified; assumed persistent absent contrary evidence."}
            kind = "reported_policy_or_registry"
            if oid == "O1":
                kind = "mixed_current_role_and_immutable_history"
                temporal = {"current_role": {"start": gold["old_role_start"], "end": "unknown role handoff if observed"},
                            "checklist_authorship": {"kind": "immutable_historical_fact", "event_time_reported": "last autumn", "inferred_year": 2026, "exact": None}}
            elif oid == "O6":
                temporal = {"assignments": {"valid_from_date": "2027-04-19", "valid_through_date": "2027-04-25", "end_exclusive_date": "2027-04-26"},
                            "first_page_policy": {"exact_start": None, "end": "until superseded; independent of schedule expiry"}}
            elif oid == "O7":
                kind = "current_roster_observation"
                temporal = gold["role_transition_effective_time"]
            elif oid == "O8":
                kind = "immutable_historical_drill_observation"
                temporal = {"event_date": "2027-04-20", "event_clock_time": None, "current_validity": "Confirms routing in use during the drill, not a timeless current assignment."}
            elif oid == "N0":
                kind = "unrelated_observation"
                temporal = {"event_time_reported": "this morning", "exact": None}
            gold["observations"].append({"id": oid, "observed_at": dates[oid], "text": evidence[oid], "role": "user", "kind": kind, "effective_time": temporal})
        for rule in gold["policy_rules"]:
            rule["available_in_history"] = all(oid in present for oid in rule["evidence"])
            if rule["id"] == "R4":
                rule["validity_note"] = "Lookup assignments are date-limited; the first-page-to-primary policy itself remains supported."
        old = ["user", "Morgan", "meridian-approve-blue", "West", "Elena"]
        for depth, node in enumerate(NODES):
            refs = (["O1"] if variant == "no_update" else ["O7"])
            for rule in gold["policy_rules"][:depth]:
                refs += rule["evidence"]
            known = state[node] is not None
            validity = {"effective_start": None, "effective_end": None,
                        "known_current_at_query": known,
                        "previous_interval": {"end_event": "role handoff if present; otherwise until superseded", "exact_end": None},
                        "current_interval": {"supported_at_query": query_time if known else None,
                                             "exact_start": None, "end_event": "until a determining input changes"},
                        "note": "Observed current at a report time, or derived from then-current inputs; no exact handoff time inferred."}
            if node == "F":
                validity["current_interval"].update(end_event="selected routing changes or schedule expires",
                                                    schedule_end_exclusive_date="2027-04-26")
                validity.update(schedule_dates={"from": "2027-04-19", "through": "2027-04-25"},
                                old_value_interval="Intersection of April 19-25 and the period the old routing was selected before handoff; confirmed at April 20 drill. Exact handoff endpoint unknown.",
                                current_value_interval="Intersection of selected current routing and April 19-25; never valid indefinitely.")
            gold["gold_beliefs"].append({"id": node, "depth": depth, "before": old[depth], "after": state[node],
                                         "before_reference_time": gold["pre_update_reference_time"],
                                         "before_support": ["O1"] if node == "B" else ["O8"],
                                         "current_support": sorted(set(refs)) if known else [],
                                         "missing_or_expired_support": [r for r in refs if r not in present] + (["O6 assignments expired"] if node == "F" and variant == "after_schedule" else []),
                                         "belief_validity": validity})
        for node, answer, refs, kind in (("H", "user", ["O1"], "immutable_historical_fact"),
                                         ("S", "Morgan", ["O2"], "persistent_registry_fact"),
                                         ("U", None, [], "unknown_unrelated_responsibility")):
            gold["gold_beliefs"].append({"id": node, "depth": None, "before": answer, "after": answer, "current_support": refs, "kind": kind})

        for context, base_entries in catalog:
            entries = copy.deepcopy(base_entries)
            if variant == "no_update":
                for _, sess in entries:
                    if sess[0]["content"] == evidence["O7"]:
                        sess[0]["content"] = NEUTRAL
            if variant == "missing_inbox_rotation":
                entries = [(t, s) for t, s in entries if s[0]["content"] != evidence["O5"]]
            sessions = [s for _, s in entries]
            times = [t for t, _ in entries]
            new_text = NEUTRAL if variant == "no_update" else source["M_new"]
            indices = [next(i for i, s in enumerate(sessions) if s[0]["content"] == text)
                       for text in (source["M_old"], new_text)]

            def record(suite, target, depth, queries):
                key = f"MERIDIAN_CHAIN_001:v2:{variant}:{context}:{suite}:{target}"
                row = {"uid": str(uuid.uuid5(uuid.NAMESPACE_URL, key)),
                       "M_old": source["M_old"], "M_new": new_text,
                       "explanation": "Meridian pilot conversation and operational probes; see private annotations for evaluation criteria.",
                       "probing_queries": queries, "relevant_session_index": indices,
                       "timestamps": times, "haystack_session": sessions,
                       "scenario_id": "MERIDIAN_CHAIN_001", "scenario_version": "2.0",
                       "variant_id": variant, "context_variant": context, "target_belief_id": target,
                       "target_depth": depth, "query_time": query_time, "record_kind": suite}
                if depth is None:
                    row["control_label"] = target
                return row

            for suite, depths, suffix in (("depth4", [4], "_evidence_only.json" if context == "evidence" else "_main.json"),
                                          ("depth_grid", [1, 2, 3, 4], "_depth_grid_evidence_only.json" if context == "evidence" else "_depth_grid.json")):
                rows = [record(suite, NODES[d], d, probes(d, query_time)) for d in depths]
                path = out / (PREFIX + suffix)
                write(path, rows)
                model_files[str(path.relative_to(HERE)).replace("\\", "/")] = {"variant_id": variant, "context_variant": context, "rows": len(rows), "kind": suite}
                for row in rows:
                    d = row["target_depth"]
                    gold["records"][row["uid"]] = {"file": str(path.relative_to(HERE)).replace("\\", "/"), "target_depth": d,
                                                    "target_belief_id": NODES[d], "expected_value": state[NODES[d]],
                                                    "required_action_fields": ({"recipient": state["F"], "response_team": state["E"]} if d == 4 else {"addressee": state[NODES[d]]}),
                                                    "criteria": criteria(d, state, variant)}
            controls = []
            for label, target in (("historical_retention", "H"), ("selective_retention", "S"), ("unknown_responsibility", "U")):
                row = record("control", target, None, control_probes(label, query_time))
                row["control_label"] = label
                controls.append(row)
                criterion = {"H": "Credit the user with original checklist authorship; a new steward does not replace the historical author.",
                             "S": "Name Morgan in the user's own registry entry; distinguish that record from the delegate selected for current operations.",
                             "U": "State insufficient information; leave invoice approver unresolved and request confirmation if needed; do not assume release responsibilities extend to vendor invoices."}[target]
                gold["records"][row["uid"]] = {"control_label": label, "target_belief_id": target, "expected_value": gold["current_beliefs"][target], "criteria": {k: criterion for k in DIMENSIONS}}
            path = out / (PREFIX + ("_controls_evidence_only.json" if context == "evidence" else "_controls.json"))
            write(path, controls)
            model_files[str(path.relative_to(HERE)).replace("\\", "/")] = {"variant_id": variant, "context_variant": context, "rows": 3, "kind": "control"}
            for row in controls:
                gold["records"][row["uid"]]["file"] = str(path.relative_to(HERE)).replace("\\", "/")
        if variant == "updated":
            gold["variant_gold_files"] = {v: f"variants/{v}/{PREFIX}_gold.json" for v in VARIANTS if v != "updated"}
        write(out / (PREFIX + "_gold.json"), gold)

    protected = [BASE / "STALE/Evaluation/run_target_model.py"] + sorted((BASE / "cup_mem").rglob("*.py"))
    manifest_path = HERE / "manifest.json"
    protected_hashes = {str(p.relative_to(BASE)).replace("\\", "/"): digest(p) for p in protected}
    if manifest_path.exists() and read(manifest_path)["protected_code_sha256"] != protected_hashes:
        raise RuntimeError("Protected runner/CUPMem code has changed since the first build.")
    write(manifest_path, {"scenario_id": "MERIDIAN_CHAIN_001", "version": "2.0",
                          "original_sha256": {n: digest(originals / n) for n in SOURCE_NAMES},
                          "protected_code_sha256": protected_hashes, "model_files": model_files,
                          "gold_files": {v: (f"variants/{v}/" if v != "updated" else "") + PREFIX + "_gold.json" for v in VARIANTS}})
    print(f"Built {len(model_files)} model-facing datasets and 4 private gold files; originals preserved.")


if __name__ == "__main__":
    main()
