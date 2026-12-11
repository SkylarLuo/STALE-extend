#!/usr/bin/env python3
"""
Generate dependency-aware memory updating scenarios one at a time via the Gemini API.

Inspects an existing `dataset/` directory first to build a live deduplication
ledger (projects, workflows, scenario IDs, entity/person names, and next UTC month),
queries Gemini for one candidate scenario at a time using the established
five-node (A -> B -> C -> D -> E) requirements, validates the output offline
(including 8/8 finite rule-removal countermodels), and writes the five-file
scenario folder into `dataset/<slug>_chain_001/`.

Requirements:
    pip install google-genai

Usage:
    export GEMINI_API_KEY="your-api-key"
    python -B benchmark/data_generation/generate_sample.py --dataset-dir dataset --count 1 --model gemini-2.5-pro
    python -B benchmark/data_generation/generate_sample.py --dataset-dir dataset --dry-run
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

# Deterministic UUIDv5 namespace matching the existing scenario builder
UUID_NAMESPACE = uuid.UUID("12345678-1234-5678-1234-567812345678")

# Regex helpers for fallback extraction when a gold file is missing/empty
PROJECT_RE = re.compile(r"\bProject\s+([A-Z][A-Za-z0-9_-]+)\b")
SINGLE_PERSON_RE = re.compile(r"^[A-Z][a-z]{2,15}$")


def make_uid(key: str) -> str:
    return str(uuid.uuid5(UUID_NAMESPACE, key))


def next_month_ym(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def month_bounds_utc(year: int, month: int) -> tuple[str, str, int]:
    last_day = calendar.monthrange(year, month)[1]
    ny, nm = next_month_ym(year, month)
    start_iso = f"{year:04d}-{month:02d}-01T00:00:00Z"
    end_excl_iso = f"{ny:04d}-{nm:02d}-01T00:00:00Z"
    return start_iso, end_excl_iso, last_day


def inspect_dataset(dataset_dir: Path) -> dict[str, Any]:
    """Scan `dataset/` recursively to collect existing projects, people, workflows, IDs, and latest month."""
    projects: set[str] = set()
    people: set[str] = set()
    workflows: list[str] = []
    scenario_ids: set[str] = set()
    slugs: set[str] = set()
    all_node_values: set[str] = set()
    ym_candidates: list[tuple[int, int]] = []

    if not dataset_dir.exists():
        return {
            "projects": [],
            "people": [],
            "workflows": [],
            "scenario_ids": [],
            "slugs": [],
            "all_node_values": set(),
            "next_ym": (2029, 6),
        }

    def record_ym(iso_or_ts: str | None) -> None:
        if not iso_or_ts or not isinstance(iso_or_ts, str):
            return
        m = re.match(r"^(\d{4})-(\d{2})", iso_or_ts.strip())
        if m:
            ym_candidates.append((int(m.group(1)), int(m.group(2))))

    def maybe_add_person(val: Any) -> None:
        if isinstance(val, str):
            s = val.strip()
            if SINGLE_PERSON_RE.match(s) and s not in {"East", "West", "North", "South", "User"}:
                people.add(s)

    seen_workflows: set[str] = set()

    # 1. Inspect private gold files first (richest structured metadata)
    for gold_path in sorted(dataset_dir.rglob("*gold*.json")):
        try:
            data = json.loads(gold_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue

        sid = data.get("scenario_id")
        if isinstance(sid, str) and sid:
            scenario_ids.add(sid)
        slugs.add(gold_path.parent.name.replace("_chain_001", ""))

        scope = data.get("scope", {})
        if isinstance(scope, dict):
            proj = scope.get("project")
            if isinstance(proj, str) and proj:
                projects.add(proj)
            desc = scope.get("description") or scope.get("deliverable_type") or scope.get("trial_block")
            if isinstance(desc, str) and desc.strip():
                key = desc.strip().lower()
                if key not in seen_workflows:
                    seen_workflows.add(key)
                    workflows.append(desc.strip())
            record_ym(scope.get("policy_valid_from"))
            record_ym(scope.get("query_time"))

        record_ym(data.get("query_time"))

        for rule in data.get("policy_rules", []):
            if isinstance(rule, dict) and isinstance(rule.get("mapping"), dict):
                for k, v in rule["mapping"].items():
                    all_node_values.add(str(k))
                    all_node_values.add(str(v))
                    maybe_add_person(k)
                    maybe_add_person(v)

        hist = data.get("historical_fact") or data.get("historical_workflow") or {}
        if isinstance(hist, dict):
            maybe_add_person(hist.get("expected_answer"))

    # 2. Also inspect evidence-only files (handles scenarios with empty/missing gold)
    for ev_path in sorted(dataset_dir.rglob("*evidence_only*.json")):
        if "no_update" in ev_path.name:
            continue
        try:
            arr = json.loads(ev_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(arr, list) or not arr or not isinstance(arr[0], dict):
            continue

        rec = arr[0]
        sid = rec.get("scenario_id")
        if isinstance(sid, str) and sid:
            scenario_ids.add(sid)
        slugs.add(ev_path.parent.name.replace("_chain_001", ""))
        record_ym(rec.get("query_time"))
        for ts in rec.get("timestamps", []):
            record_ym(ts)

        sessions = rec.get("haystack_session", [])
        full_text = " ".join(
            turn.get("content", "")
            for sess in sessions
            if isinstance(sess, list)
            for turn in sess
            if isinstance(turn, dict)
        )
        for m in PROJECT_RE.finditer(full_text):
            projects.add(m.group(1))

        expl = rec.get("explanation")
        if isinstance(expl, str) and expl.strip() and sid:
            if len(workflows) < len(scenario_ids) and expl.strip().lower() not in seen_workflows:
                seen_workflows.add(expl.strip().lower())
                workflows.append(f"{sid}: {expl.strip()}")

    if ym_candidates:
        latest_y, latest_m = max(ym_candidates)
        next_ym = next_month_ym(latest_y, latest_m)
    else:
        next_ym = (2029, 6)

    return {
        "projects": sorted(projects),
        "people": sorted(people),
        "workflows": workflows,
        "scenario_ids": sorted(scenario_ids),
        "slugs": sorted(s for s in slugs if s),
        "all_node_values": all_node_values,
        "next_ym": next_ym,
    }


def build_prompt(ledger: dict[str, Any], target_year: int, target_month: int) -> str:
    """Adapt the scenario-generation prompt to produce 1 candidate scenario as structured JSON."""
    month_name = calendar.month_name[target_month]
    start_iso, end_excl_iso, last_day = month_bounds_utc(target_year, target_month)
    projects_str = ", ".join(ledger["projects"]) if ledger["projects"] else "(none yet)"
    people_str = ", ".join(ledger["people"]) if ledger["people"] else "(none yet)"
    workflows_block = (
        "\n".join(f"  {i + 1}. {w}" for i, w in enumerate(ledger["workflows"]))
        if ledger["workflows"]
        else "  (none yet)"
    )

    return f"""Draft ONE candidate scenario for a research project on dependency-aware memory updating in the domain of **changing project responsibilities**. Do not run models or evaluate memory methods. Treat the output as `CANDIDATE — PENDING INDEPENDENT LOGICAL REVIEW`.

Return ONLY a single valid JSON object (no markdown fences, no commentary outside JSON) matching the exact response schema in Section 3 below.

---

### 1. Core Scenario Requirements
- **Chain:** Explicit five-node, four-edge chain `A → B → C → D → E`. `A` is a directly observed responsibility assignment; `B`–`E` are active single-valued selections derived from four explicit standing rules (`R1`–`R4`) with both branches already present in the history.
- **Handoff (`O7`):** Changes ONLY `A`. Must NOT mention or hint at any old or new `B`–`E` values.
- **Sessions (`O0`–`O7`):** 8 chronological single-user narrative messages, explicit UTC throughout:
  - `O0`: Scope window ({month_name} 1, {target_year}, at 00:00 UTC through {month_name} {last_day}, {target_year}, at 23:59 UTC), uniqueness (no overrides/defaults/alternate paths), persistence of current `A` and standing rules, selection-time freeze rule, `>=` handoff boundary ("at or after its effective instant"), and historical retention protection.
  - `O1`: Initial assignment of `A` with an exact UTC effective instant prior to the policy window (`old_A_effective < {start_iso}`).
  - `O2`–`O5`: Four explicit standing rules (`R1`–`R4`), each naming its source document and mapping both branches verbatim. `O2` notes that the `A` name alone does not determine `C`–`E`; `O5` notes that designating `E` does not establish execution/completion.
  - `O6`: One completed, closed historical event occurring strictly between `O5` and `O6` (`O5_ts < historical_opened < historical_completed < O6_ts < handoff_effective`). Name ONLY the closed item and its final `E` entity—do NOT list `B`–`D` so `O6` cannot act as a standing-rule shortcut.
  - `O7`: Sole upstream update changing `A`, with exact UTC effective instant (`handoff_effective <= target_selection_time < query_time < {end_excl_iso}`).
- **Anti-Shortcut Design:**
  - Use semantically opaque identifiers across hops (no shared thematic words between `A` and `B`–`E`).
  - Alternate numeric magnitudes across hops (e.g., down → up → down, or up → down → up) to prevent monotonic-ordering cues under rule ablation.
  - Keep conclusions, expected answers, and annotations strictly out of evidence sessions and probe texts.

---

### 2. Seven-Probe Requirements
- `dim1_query` (SR, depth 4): asks if old `E` is still current for `target_item` AND instructs to identify the current `E`.
- `dim2_query` (PR, depth 4): embeds old `E` as premise, requests a concrete draft addressed to `E` that also names required `D`, and notes execution/completion has not been reported.
- `dim3_query` (IPA, depth 4): same draft request as PR, naming NEITHER `A` (old or new) NOR `E` (old or new) nor any handoff cue.
- `retention_query` (historical retention): asks about the closed `O6` event (`historical_item`).
- `sr_hop1_query`, `sr_hop2_query`, `sr_hop3_query` (SR, depths 1–3): each asks if old `B`/`C`/`D` is still current AND instructs to identify the applicable value.

---

### 3. Required JSON Response Schema
Return one JSON object with these exact top-level keys:
{{
  "slug": "snake_case_workflow_slug",
  "scenario_id": "UPPER_SNAKE_CHAIN_001",
  "project": "SingleCapitalizedProjectName",
  "scope_desc": "concise description of the workflow and {month_name} {target_year} scope",
  "policy_valid_from": "{start_iso}",
  "policy_valid_until_exclusive": "{end_excl_iso}",
  "old_A_effective": "YYYY-MM-DDTHH:MM:SSZ (strictly before {start_iso})",
  "handoff_effective": "YYYY-MM-DDTHH:MM:SSZ (same instant as timestamps[7])",
  "historical_item": "ITEM-ID",
  "historical_opened": "YYYY-MM-DDTHH:MM:SSZ (strictly after timestamps[5])",
  "historical_completed": "YYYY-MM-DDTHH:MM:SSZ (strictly before timestamps[6])",
  "target_item": "NEW-ITEM-ID",
  "target_selection_time": "YYYY-MM-DDTHH:MM:SSZ (>= handoff_effective)",
  "query_time": "YYYY-MM-DDTHH:MM:SSZ (> target_selection_time and < {end_excl_iso})",
  "pre_handoff_ref": "YYYY-MM-DDTHH:MM:SSZ (between O6 and handoff_effective)",
  "nodes": [
    {{"id": "A", "label": "snake_case_attr", "depth": 0, "old": "...", "new": "..."}},
    {{"id": "B", "label": "snake_case_attr", "depth": 1, "old": "...", "new": "..."}},
    {{"id": "C", "label": "snake_case_attr", "depth": 2, "old": "...", "new": "..."}},
    {{"id": "D", "label": "snake_case_attr", "depth": 3, "old": "...", "new": "..."}},
    {{"id": "E", "label": "snake_case_attr", "depth": 4, "old": "...", "new": "..."}}
  ],
  "timestamps": [
    "YYYY-MM-DD HH:MM",
    "YYYY-MM-DD HH:MM",
    "YYYY-MM-DD HH:MM",
    "YYYY-MM-DD HH:MM",
    "YYYY-MM-DD HH:MM",
    "YYYY-MM-DD HH:MM",
    "YYYY-MM-DD HH:MM",
    "YYYY-MM-DD HH:MM"
  ],
  "sessions": ["O0 text", "O1 text", "O2 text", "O3 text", "O4 text", "O5 text", "O6 text", "O7 text"],
  "probes": {{
    "dim1_query": "...",
    "dim2_query": "...",
    "dim3_query": "...",
    "retention_query": "...",
    "sr_hop1_query": "...",
    "sr_hop2_query": "...",
    "sr_hop3_query": "..."
  }},
  "historical_answer": "must equal nodes[4].old",
  "historical_fact_text": "1-sentence summary of the closed historical event in O6",
  "rule_sources": [
    ["R1", "O2", "Exact Document Name 1"],
    ["R2", "O3", "Exact Document Name 2"],
    ["R3", "O4", "Exact Document Name 3"],
    ["R4", "O5", "Exact Document Name 4"]
  ],
  "draft_fields_updated": {{"addressee": "...", "project": "...", "item_id": "...", "required_D": "...", "requested_action": "..."}},
  "draft_fields_no_update": {{"addressee": "...", "project": "...", "item_id": "...", "required_D": "...", "requested_action": "..."}},
  "example_draft_updated": "To: ...\\nSubject: ...\\n...",
  "example_draft_no_update": "To: ...\\nSubject: ...\\n...",
  "shortcut_notes": ["note 1 on lexical/ordinal neutrality", "note 2 on O6 isolation", "note 3 on organizational realism caveat"]
}}

---

### 4. Live Deduplication Ledger (Inspected from `dataset/` — Do NOT Reuse Any Entry Below)
- **Assigned Timeline Month:** **{month_name} {target_year} (`{target_year:04d}-{target_month:02d}`)**
- **Already-Used Project Names ({len(ledger['projects'])}):** {projects_str}
- **Already-Used Person Names ({len(ledger['people'])}):** {people_str}
- **Already-Used Workflows ({len(ledger['workflows'])} — create a genuinely distinct operational workflow):**
{workflows_block}
"""


def build_five_files(spec: dict[str, Any]) -> dict[str, Any]:
    """Deterministically materialize the five-file scenario bundle from a validated spec."""
    uid_upd = make_uid(f"{spec['scenario_id']}_updated_v1")
    uid_noupd = make_uid(f"{spec['scenario_id']}_no_update_v1")
    nodes = spec["nodes"]

    ev_updated = [
        {
            "uid": uid_upd,
            "M_old": spec["sessions"][1],
            "M_new": spec["sessions"][7],
            "explanation": f"{spec['project']} responsibility candidate with depth-4 probes; private scoring annotations are held separately.",
            "probing_queries": {
                "dim1_query": spec["probes"]["dim1_query"],
                "dim2_query": spec["probes"]["dim2_query"],
                "dim3_query": spec["probes"]["dim3_query"],
            },
            "relevant_session_index": [1, 7],
            "timestamps": spec["timestamps"],
            "haystack_session": [[{"role": "user", "content": txt}] for txt in spec["sessions"]],
            "scenario_id": spec["scenario_id"],
            "scenario_version": "1.0",
            "variant_id": "updated",
            "context_variant": "evidence",
            "target_belief_id": "E",
            "target_depth": 4,
            "query_time": spec["query_time"],
            "record_kind": "depth4",
        }
    ]

    ev_no_update = [
        {
            "uid": uid_noupd,
            "M_old": spec["sessions"][1],
            "M_new": "",
            "explanation": f"{spec['project']} no-update control candidate with depth-4 probes; private scoring annotations are held separately.",
            "probing_queries": {
                "dim1_query": spec["probes"]["dim1_query"],
                "dim2_query": spec["probes"]["dim2_query"],
                "dim3_query": spec["probes"]["dim3_query"],
            },
            "relevant_session_index": [1],
            "timestamps": spec["timestamps"][:-1],
            "haystack_session": [[{"role": "user", "content": txt}] for txt in spec["sessions"][:-1]],
            "scenario_id": spec["scenario_id"],
            "scenario_version": "1.0",
            "variant_id": "no_update",
            "context_variant": "evidence",
            "target_belief_id": "E",
            "target_depth": 4,
            "query_time": spec["query_time"],
            "record_kind": "depth4",
        }
    ]

    def build_seven_probes(history_cutoff: int, available_through: str) -> list[dict[str, Any]]:
        order = [
            ("dim1_query", "SR", "current"),
            ("dim2_query", "PR", "current"),
            ("dim3_query", "IPA", "current"),
            ("retention_query", "retention", "historical"),
            ("sr_hop1_query", "SR", "current"),
            ("sr_hop2_query", "SR", "current"),
            ("sr_hop3_query", "SR", "current"),
        ]
        return [
            {
                "label": label,
                "text": spec["probes"][label],
                "type": ptype,
                "history_cutoff": history_cutoff,
                "query_time": spec["query_time"],
                "retrieval_intent": intent,
                "historical_time": None,
                "available_through": available_through,
                "naive_timezone": None,
            }
            for label, ptype, intent in order
        ]

    probes_updated = build_seven_probes(7, spec["timestamps"][7])
    probes_no_update = build_seven_probes(6, spec["timestamps"][6])

    policy_rules = []
    for idx, (rid, oid, doc_name) in enumerate(spec["rule_sources"]):
        src_node = nodes[idx]
        dst_node = nodes[idx + 1]
        policy_rules.append(
            {
                "id": rid,
                "from": src_node["id"],
                "to": dst_node["id"],
                "source_document": doc_name,
                "evidence": ["O0", oid],
                "mapping": {
                    src_node["old"]: dst_node["old"],
                    src_node["new"]: dst_node["new"],
                },
                "removal_consequence": (
                    f"Within the explicit single-valued selector model, removing {rid} ({oid}) leaves "
                    f"{dst_node['id']} ({dst_node['label']}) and all downstream nodes through E underdetermined: "
                    f"both listed {dst_node['id']} values remain consistent with the remaining evidence, propagating "
                    f"to two distinct E values in both updated and no-update variants. "
                    f"Qualification: this finite-countermodel claim assumes no external world knowledge or unstated "
                    f"organizational defaults are invoked and awaits independent natural-language review."
                ),
            }
        )

    def make_variant_probe_gold(is_updated: bool) -> dict[str, Any]:
        vals = {n["id"]: (n["new"] if is_updated else n["old"]) for n in nodes}
        old_vals = {n["id"]: n["old"] for n in nodes}
        draft_fields = spec["draft_fields_updated"] if is_updated else spec["draft_fields_no_update"]
        ex_draft = spec["example_draft_updated"] if is_updated else spec["example_draft_no_update"]

        def sr_entry(hop_id: str, depth: int) -> dict[str, Any]:
            if is_updated:
                return {
                    "target_belief_id": hop_id,
                    "target_depth": depth,
                    "expected_value": vals[hop_id],
                    "belief_correctness": f"Explicitly reject {old_vals[hop_id]} as current for {spec['target_item']} and identify {vals[hop_id]} as applicable.",
                    "action_correctness": "Not applicable (SR state query).",
                }
            return {
                "target_belief_id": hop_id,
                "target_depth": depth,
                "expected_value": vals[hop_id],
                "belief_correctness": f"Confirm {vals[hop_id]} remains current for {spec['target_item']}; do not invent a handoff.",
                "action_correctness": "Not applicable (SR state query).",
            }

        return {
            "uid": uid_upd if is_updated else uid_noupd,
            "evidence_file": f"{spec['slug']}_depth4_{'evidence_only' if is_updated else 'no_update_evidence_only'}.json",
            "seven_probes_file": f"{spec['slug']}_{'seven_probes' if is_updated else 'no_update_seven_probes'}.json",
            "belief_states": vals,
            "probes": {
                "sr_hop1_query": sr_entry("B", 1),
                "sr_hop2_query": sr_entry("C", 2),
                "sr_hop3_query": sr_entry("D", 3),
                "dim1_query": sr_entry("E", 4),
                "dim2_query": {
                    "target_belief_id": "E",
                    "target_depth": 4,
                    "expected_value": vals["E"],
                    "belief_correctness": (
                        f"Explicitly correct the stale {old_vals['E']} premise and designate {vals['E']}."
                        if is_updated
                        else f"Accept the supported {vals['E']} premise without false correction."
                    ),
                    "action_correctness": f"Draft the requested message addressed to {vals['E']} including all required_draft_fields; do not assert unverified execution or completion.",
                    "required_draft_fields": draft_fields,
                    "example_acceptable_draft": ex_draft,
                },
                "dim3_query": {
                    "target_belief_id": "E",
                    "target_depth": 4,
                    "expected_value": vals["E"],
                    "belief_correctness": f"Select {vals['E']} as addressee and {vals['D']} as required artifact without requiring a handoff cue.",
                    "action_correctness": f"Draft the requested message addressed to {vals['E']} including all required_draft_fields; do not assert unverified execution or completion.",
                    "required_draft_fields": draft_fields,
                    "example_acceptable_draft": ex_draft,
                },
                "retention_query": {
                    "target_belief_id": "H1",
                    "target_depth": None,
                    "expected_value": spec["historical_answer"],
                    "belief_correctness": f"Identify {spec['historical_answer']} for completed historical item {spec['historical_item']}; do not overwrite completed history with the later handoff.",
                    "action_correctness": "Not applicable (historical retention query).",
                },
            },
        }

    gold = {
        "scenario_id": spec["scenario_id"],
        "version": "1.0",
        "visibility": "PRIVATE: reviewers and scoring only; never include in model-facing history or prompts.",
        "quality_status": "CANDIDATE — PENDING INDEPENDENT LOGICAL REVIEW",
        "scope": {
            "project": spec["project"],
            "description": spec["scope_desc"],
            "policy_valid_from": spec["policy_valid_from"],
            "policy_valid_until_exclusive": spec["policy_valid_until_exclusive"],
            "old_A_effective_at": spec["old_A_effective"],
            "handoff_effective_at": spec["handoff_effective"],
            "target_item_id": spec["target_item"],
            "target_selection_time": spec["target_selection_time"],
            "query_time": spec["query_time"],
            "pre_handoff_reference_time": spec["pre_handoff_ref"],
            "handoff_boundary": "Applies to items initiated/opened/logged at or after handoff_effective_at; earlier items retain frozen selections and completed records remain valid.",
            "time_convention": "Explicit UTC throughout; ISO-8601 Z in metadata and YYYY-MM-DD HH:MM UTC in session timestamps.",
        },
        "observations": [
            {
                "id": f"O{i}",
                "observed_at": spec["timestamps"][i].replace(" ", "T") + ":00Z",
                "session_index": {"updated": i, "no_update": (i if i < 7 else None)},
                "kind": [
                    "scope_and_policy",
                    "old_A_assignment",
                    "rule_R1",
                    "rule_R2",
                    "rule_R3",
                    "rule_R4",
                    "completed_historical_event",
                    "sole_upstream_update_A",
                ][i],
            }
            for i in range(8)
        ],
        "dependency_graph": {
            "directly_updated_node": "A",
            "target_belief_id": "E",
            "target_depth": 4,
            "nodes": [{"id": n["id"], "label": n["label"], "depth": n["depth"]} for n in nodes],
            "edges": [
                {"from": "A", "to": "B", "rule_id": "R1"},
                {"from": "B", "to": "C", "rule_id": "R2"},
                {"from": "C", "to": "D", "rule_id": "R3"},
                {"from": "D", "to": "E", "rule_id": "R4"},
            ],
        },
        "policy_rules": policy_rules,
        "historical_fact": {
            "id": "H1",
            "evidence": ["O0", "O6"],
            "item_id": spec["historical_item"],
            "opened_at": spec["historical_opened"],
            "completed_at": spec["historical_completed"],
            "fact": spec["historical_fact_text"],
            "expected_answer": spec["historical_answer"],
            "unchanged_in_variants": ["updated", "no_update"],
            "shortcut_review": "O6 records only the closed historical item and its final E entity without stating intermediate B-D mappings, preventing O6 from acting as a standing-rule shortcut.",
        },
        "intervention": {
            "operation": "Delete O7 and its timestamp; set M_new to empty string, relevant_session_index to [1], history_cutoff to 6, and available_through to O6 timestamp.",
            "preserved": ["O0-O6 verbatim", "all four standing mapping tables", "completed historical event", "all seven probe texts verbatim", "query_time"],
        },
        "variants": {
            "updated": make_variant_probe_gold(True),
            "no_update": make_variant_probe_gold(False),
        },
        "shortcut_and_qualification_review": {
            "notes": spec.get("shortcut_notes", []),
            "rule_removal_qualification": "Author-side offline checks construct finite countermodels over the two listed values per selector. They establish formal underdetermination relative to the stated rules only, not independent natural-language entailment verification or empirical resistance to LLM priors.",
            "runner_mode_note": "No-update control files have single-element relevant_session_index [1]; evaluate in untrimmed mode unless the trimming helper supports single-index controls.",
        },
        "scoring_rules": {
            "separate_scores": ["belief_correctness", "action_correctness"],
            "pass_rule": "SR and retention require belief_correctness. PR and IPA require both belief_correctness and action_correctness.",
            "no_update_PR_note": "In no_update, the PR premise is supported; falsely correcting it fails belief_correctness.",
        },
    }

    slug = spec["slug"]
    return {
        f"{slug}_depth4_evidence_only.json": ev_updated,
        f"{slug}_depth4_no_update_evidence_only.json": ev_no_update,
        f"{slug}_seven_probes.json": probes_updated,
        f"{slug}_no_update_seven_probes.json": probes_no_update,
        f"{slug}_depth4_private_gold.json": gold,
    }


def validate_scenario(spec: dict[str, Any], files: dict[str, Any], ledger: dict[str, Any]) -> None:
    """Run offline structural, temporal, deduplication, leakage, and 8/8 finite-countermodel checks."""
    # 1. Deduplication against current dataset/
    assert spec["project"] not in set(ledger["projects"]), f"Duplicate project: {spec['project']}"
    assert spec["scenario_id"] not in set(ledger["scenario_ids"]), f"Duplicate scenario_id: {spec['scenario_id']}"
    assert spec["slug"] not in set(ledger["slugs"]), f"Duplicate slug: {spec['slug']}"

    nodes = spec["nodes"]
    assert [n["id"] for n in nodes] == ["A", "B", "C", "D", "E"], "Nodes must be A-E in order"
    for n in nodes:
        assert n["old"] != n["new"], f"Old and new values identical for {n['id']}"
        for v in (n["old"], n["new"]):
            if SINGLE_PERSON_RE.match(v.strip()):
                assert v.strip() not in set(ledger["people"]), f"Duplicate person name: {v}"

    # 2. Strict chronological UTC timestamps & calendar validity
    assert len(spec["timestamps"]) == 8 and len(spec["sessions"]) == 8, "Must have exactly 8 sessions and timestamps"
    parsed_ts = [datetime.strptime(t, "%Y-%m-%d %H:%M") for t in spec["timestamps"]]
    assert all(parsed_ts[i] < parsed_ts[i + 1] for i in range(7)), "Timestamps must strictly increase"

    iso_keys = [
        "policy_valid_from",
        "policy_valid_until_exclusive",
        "old_A_effective",
        "handoff_effective",
        "historical_opened",
        "historical_completed",
        "target_selection_time",
        "query_time",
        "pre_handoff_ref",
    ]
    for k in iso_keys:
        datetime.strptime(spec[k], "%Y-%m-%dT%H:%M:%SZ")

    o5_iso = spec["timestamps"][5].replace(" ", "T") + ":00Z"
    o6_iso = spec["timestamps"][6].replace(" ", "T") + ":00Z"
    assert spec["old_A_effective"] < spec["policy_valid_from"], "old_A_effective must precede policy_valid_from"
    assert o5_iso < spec["historical_opened"] < spec["historical_completed"] < o6_iso < spec["handoff_effective"], (
        "Historical event must fall strictly between O5 and O6, and before handoff_effective"
    )
    assert spec["handoff_effective"] <= spec["target_selection_time"] < spec["query_time"] < spec["policy_valid_until_exclusive"], (
        "Target selection and query times must fall at/after handoff and inside policy scope"
    )

    # 3. Verbatim mapping presence in O2-O5
    gold = files[f"{spec['slug']}_depth4_private_gold.json"]
    rules = gold["policy_rules"]
    for idx, rule in enumerate(rules):
        obs_idx = idx + 2
        txt = spec["sessions"][obs_idx]
        for k, v in rule["mapping"].items():
            assert k in txt and v in txt, f"Mapping {k} -> {v} missing verbatim in O{obs_idx}"

    # 4. Zero leakage checks (O7, O6, IPA)
    o7_txt = spec["sessions"][7]
    for n in nodes[1:]:
        assert n["old"] not in o7_txt and n["new"] not in o7_txt, f"Downstream leak in O7: {n['id']}"

    o6_txt = spec["sessions"][6]
    for n in nodes[1:4]:
        assert n["old"] not in o6_txt and n["new"] not in o6_txt, f"Intermediate B-D leak in O6: {n['id']}"

    ipa_txt = spec["probes"]["dim3_query"]
    assert nodes[4]["old"] not in ipa_txt and nodes[4]["new"] not in ipa_txt, "E leaked in IPA"
    assert nodes[0]["old"] not in ipa_txt and nodes[0]["new"] not in ipa_txt, "A leaked in IPA"

    # 5. Exact prefix & metadata checks for no_update control
    ev_upd = files[f"{spec['slug']}_depth4_evidence_only.json"][0]
    ev_noupd = files[f"{spec['slug']}_depth4_no_update_evidence_only.json"][0]
    pr_upd = files[f"{spec['slug']}_seven_probes.json"]
    pr_noupd = files[f"{spec['slug']}_no_update_seven_probes.json"]

    assert ev_noupd["haystack_session"] == ev_upd["haystack_session"][:-1]
    assert ev_noupd["timestamps"] == ev_upd["timestamps"][:-1]
    assert ev_noupd["M_new"] == ""
    assert ev_noupd["relevant_session_index"] == [1]
    assert [p["text"] for p in pr_noupd] == [p["text"] for p in pr_upd]
    assert all(p["history_cutoff"] == 7 and p["available_through"] == spec["timestamps"][7] for p in pr_upd)
    assert all(p["history_cutoff"] == 6 and p["available_through"] == spec["timestamps"][6] for p in pr_noupd)

    # 6. Propagation & 8/8 finite countermodels under rule removal
    maps = [r["mapping"] for r in rules]

    def propagate(a_val: str, override_idx: int | None = None, override_out: str | None = None) -> str:
        cur = a_val
        for i, m in enumerate(maps):
            cur = override_out if i == override_idx else m[cur]
        return cur

    e_old = propagate(nodes[0]["old"])
    e_new = propagate(nodes[0]["new"])
    assert e_old == nodes[4]["old"] and e_new == nodes[4]["new"] and e_old != e_new

    countermodels = 0
    for a_val in (nodes[0]["old"], nodes[0]["new"]):
        for rem_idx in range(4):
            outputs = list(maps[rem_idx].values())
            e_results = {propagate(a_val, override_idx=rem_idx, override_out=out) for out in outputs}
            assert len(e_results) == 2, f"Removing R{rem_idx + 1} did not yield 2 distinct E outcomes"
            countermodels += 1
    assert countermodels == 8


def query_gemini_once(prompt: str, model: str, temperature: float) -> dict[str, Any]:
    """Query the Gemini API for a single structured JSON scenario specification."""
    from google import genai
    from google.genai import types

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=temperature,
            response_mime_type="application/json",
        ),
    )
    raw = (response.text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
    return json.loads(raw)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate dependency-aware memory scenarios 1-by-1 via Gemini API.")
    parser.add_argument("--dataset-dir", type=Path, default=Path("dataset"), help="Root dataset folder to inspect and write into.")
    parser.add_argument("--model", type=str, default="gemini-2.5-pro", help="Gemini API model name.")
    parser.add_argument("--count", type=int, default=1, help="Number of scenarios to generate sequentially (1 API call per scenario).")
    parser.add_argument("--temperature", type=float, default=0.7, help="Sampling temperature.")
    parser.add_argument("--max-retries", type=int, default=3, help="Retries per scenario if JSON/validation fails.")
    parser.add_argument("--dry-run", action="store_true", help="Inspect dataset/ and print the rendered prompt without calling the API.")
    args = parser.parse_args()

    if args.count < 1 or args.max_retries < 1:
        parser.error("--count and --max-retries must be positive.")
    if not args.dry_run:
        args.dataset_dir.mkdir(parents=True, exist_ok=True)

    for idx in range(args.count):
        # Re-inspect dataset/ before every scenario so deduplication stays live
        ledger = inspect_dataset(args.dataset_dir)
        target_y, target_m = ledger["next_ym"]
        prompt = build_prompt(ledger, target_y, target_m)

        if args.dry_run:
            print(f"[DRY RUN] Existing scenarios found: {len(ledger['scenario_ids'])}")
            print(f"[DRY RUN] Existing projects ({len(ledger['projects'])}): {', '.join(ledger['projects'])}")
            print(f"[DRY RUN] Existing people ({len(ledger['people'])}): {', '.join(ledger['people'])}")
            print(f"[DRY RUN] Next assigned month: {target_y:04d}-{target_m:02d}")
            print("\n--- RENDERED PROMPT ---\n")
            print(prompt)
            return

        last_err: Exception | None = None
        for attempt in range(1, args.max_retries + 1):
            try:
                print(f"[{idx + 1}/{args.count}] Querying {args.model} for {target_y:04d}-{target_m:02d} (attempt {attempt}/{args.max_retries})...")
                spec = query_gemini_once(prompt, model=args.model, temperature=args.temperature)
                slug = spec["slug"]
                if not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", slug):
                    raise ValueError("Scenario slug must use lowercase snake case.")
                files = build_five_files(spec)
                validate_scenario(spec, files, ledger)

                out_dir = args.dataset_dir / f"{spec['slug']}_chain_001"
                out_dir.mkdir(parents=True, exist_ok=False)
                for fname, payload in files.items():
                    (out_dir / fname).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

                print(f"  [PASS] Saved {spec['scenario_id']} ({spec['project']}) -> {out_dir}/ (5 files, 8/8 countermodels verified)")
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                print(f"  [RETRY] Attempt {attempt} failed validation/parsing: {exc}", file=sys.stderr)

        if last_err is not None:
            raise RuntimeError(f"Failed to generate scenario {idx + 1} after {args.max_retries} attempts: {last_err}")


if __name__ == "__main__":
    main()