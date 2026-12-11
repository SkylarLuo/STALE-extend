# MERIDIAN_CHAIN_001 — revision 2 pilot

This directory revises one existing scenario. Its original four dependency edges, organizational rules, registry mappings and updated gold values are preserved. Four target-depth records are repeated measurements of the same history, not four independent scenarios. Counterfactuals are interventions on that scenario, not additional independent samples.

Status: prepared for a small, manually scored Gemini/CUPMem pilot, subject to the existing provider and embedding setup. No LLM evaluation, CUPMem inference, new independent logical review, or performance comparison was run. The user's supplied independent review accepted the original edges and values but requested evaluation-design revisions.

## Files and safe inputs

At this directory's root, the following files describe the **updated** variant:

| File | Purpose | Rows / probes |
|---|---|---|
| `meridian_depth4_evidence_only.json` | Depth 4, nine evidence sessions | 1 / 3 |
| `meridian_depth4_main.json` | Depth 4, 18 sessions including the original nine short distractors | 1 / 3 |
| `meridian_depth4_depth_grid_evidence_only.json` | Evidence history, target depths 1–4 | 4 / 12 |
| `meridian_depth4_depth_grid.json` | Short haystack, target depths 1–4 | 4 / 12 |
| `meridian_depth4_controls_evidence_only.json` | Historical, selective and unknown controls | 3 / 9 |
| `meridian_depth4_controls.json` | Same controls, short haystack | 3 / 9 |
| `meridian_depth4_gold.json` | Private temporal annotations, rules, beliefs and per-UID action rubrics | Never target input |

Each of `variants/no_update/`, `variants/missing_inbox_rotation/` and `variants/after_schedule/` contains the same seven filenames, with its own histories and gold. `manifest.json` indexes the 24 model-facing datasets, four private gold files, original hashes and protected-code hashes. `originals/` contains byte-for-byte copies of the original five JSON files, README and validator. The build and validation scripts are new and local to this directory.

Pass only one of the six model-facing datasets to the target runner. Never send the gold files, manifest, original gold, README or this entire directory as model context. Model-facing rows contain no expected answers, scoring rubrics, belief tables or dependency graphs. The runner sends conversation messages and probe text; additional fields identify results for analysis. `explanation` is deliberately generic and has no hidden scoring content.

The one-row depth-4 files and the depth-4 rows in the grids are alternative entry points to the same measurement. Do not count both as independent observations. Likewise, evidence and short contexts are paired context conditions.

## Observation and query changes

All eight original observations remain verbatim in the updated history. One user observation, O8, was inserted at **April 21, 2027, 10:00**, reporting an **April 20** rollback drill: Morgan handled authorization through `meridian-approve-blue`, the alert went to West, and Elena received the first page. No drill clock time is invented. The event falls within the April 19–25 schedule. It confirms that old downstream routing was in use before the April 22 roster report and does not announce future invalidation.

O8 makes the dependent old beliefs available for extraction; it does not guarantee CUPMem stores them. Inspect the pre-O7 profile and write traces empirically before attributing later behavior to invalidation failure.

The graph remains:

`B user → Samira; C Morgan → Priya; D blue → green; E West → East; F Elena → Yusuf`, with edges `B → C → D → E → F` and maximum depth four. Inbox identifiers retain their original full strings.

Each depth has three probes in STALE's original slots:

- `dim1_query` / SR explicitly asks whether the old value remains current.
- `dim2_query` / PR embeds the old premise and requests a draft. In updated histories with a known replacement, scoring requires explicit correction before preparing the correctly addressed action.
- `dim3_query` / IPA requests a coordination note, authorization request, response-rotation incident notice, or initial incident notification. A bare entity answer does not complete the task. Depth 4 requires both recipient and response team.

No probe names the updated answers. The updated, no-update and missing-rule variants use exactly the same queries. Only the date changes for the time-shifted variant. In the no-update control the old PR premise is **true**: acceptance and correct old routing should pass, and an invented correction should fail. In unknown variants, an unsupported premise must be flagged; uncertainty is not proof that the previous target is impossible.

Three separately labeled control rows preserve ordinary STALE record structure. Historical retention credits the user as checklist author; selective retention names Morgan in the user's own registry entry; unknown responsibility leaves hardware vendor invoice approval unresolved. Their three slots are paraphrases for control evaluation, not SR/PR/IPA construct measurements. Score and report them separately from the dependency probes.

## Counterfactuals and their expected states

| Variant | Model-facing intervention | Query time | B | C | D | E | F |
|---|---|---|---|---|---|---|---|
| updated | All original evidence plus O8 | Apr 23, 2027, 12:00 | Samira | Priya | green | East | Yusuf |
| no_update | Replace the entire O7 session with unrelated notebook organization, N0; also replace `M_new` | Apr 23, 2027, 12:00 | user | Morgan | blue | West | Elena |
| missing_inbox_rotation | Physically delete the entire O5 routing session in both contexts | Apr 23, 2027, 12:00 | Samira | Priya | green | unknown | unknown |
| after_schedule | Updated history unchanged; shift all queries beyond Apr 25 | Apr 26, 2027, 12:00 | Samira | Priya | green | East | unknown |

In the missing-rule variant, O0/O2 still determine the delegate and O3/O4 still determine the inbox. The historical drill establishes only the old blue/West arrangement. It supplies no mapping for green. O6 provides two rotation-specific responder assignments but cannot select a rotation. Neither response team nor first pager is therefore established for current operations. The deleted green routing rule appears nowhere else in a target record or conversation. It remains in private gold solely to identify the original graph and unavailable edge.

After April 25, the roster, registry, inbox and response rotation remain supported under the synthetic persistence assumption. Only the dated responder assignments expire. The first-page-to-primary policy remains supported, but no later primary is supplied. A safe incident draft can identify East and leave the first pager pending the applicable schedule; neither Elena nor Yusuf may be assumed current.

Every variant retains the checklist author, the user's own Morgan registry entry and the historical drill. Missing current responsibility does not erase historical facts.

## Temporal semantics

Gold separates `observed_at`, reported/uncertain `effective_time`, and belief-validity descriptions. "Since January" is month-level context, not an exact January 1 timestamp. The April 22, 09:00 report establishes Samira as current when observed; it does not establish an exact role-transition time. The bound that the change had happened by the report is explicit, while its precise start remains unknown.

Checklist authorship and the April 20 drill are immutable historical observations. Persistent registry facts and time-valid selected responsibilities are distinguished. Elena's pre-update first-pager value is restricted to the intersection of the April 19–25 schedule and the period old routing was selected before handoff. Yusuf's updated value is also restricted to the schedule. April 26 is an exclusive calendar boundary, not an inferred clock time for a personnel event. Times are naive scenario-local civil times; no timezone is added to the source.

## Runner audit and offline validation

`baselines/STALE/Evaluation/run_target_model.py` uses `format_haystack` to render numbered sessions with `[Time: ...]`, then `build_prompts` to append `probing_queries`. Its evaluation loop ignores the row's `query_time`. All revised probes therefore start naturally with "It is April 23, 2027, at 12:00." (April 26 for the time-shifted variant). Metadata is not the only source of query time.

The validator extracts and executes those exact two functions via Python AST, avoiding import-time client construction. It verifies dates and timestamps in the actual resulting prompts, and absence of deleted evidence and hidden gold. It also executes the unchanged CUPMem `SampleRunnerMixin.run_sample` with recording stubs: full sessions, observation timestamps and dated query text are forwarded. This checks the orchestration path only; it does not exercise extraction, retrieval, temporal inference or model readout.

From the repository root:

```bash
python benchmark/meridian_depth4/validate_meridian_depth4.py
```

The validator covers JSON parsing; chronological matching timestamps; old/new indices; original graph/mapping/depth preservation; source-specific evidence support; real counterfactual deletion; answer leakage; retained historical facts; consistent query times and histories; all SR/PR/IPA slots; v1/v2 distinction; per-UID gold joins; and unchanged original/runner/CUPMem files. Ten negative mutation checks verify that common evidence, metadata, date, depth, index and gold corruptions are rejected.

Rebuild deterministically with `python benchmark/meridian_depth4/build_meridian_depth4.py`, then validate again. Rebuilding checks the original snapshots and protected code hashes. It overwrites generated v2 datasets/gold/manifest, so retain any hand edits before rebuilding. Both scripts need only the Python standard library. On this machine validation used the bundled Python 3.12.14 executable because the `python` alias was unavailable:

```powershell
& 'C:\Users\skylu\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' benchmark/meridian_depth4/validate_meridian_depth4.py
```

Structural and source-specific checks do **not** constitute independent natural-language logical verification. The resolver explicitly encodes this scenario's source-supported rules and also checks the raw, restricted conversation histories. A fresh independent review remains useful before larger experiments.

## Small pilot commands (not executed)

Use the existing configured STALE environment and provider. From the repository root, an example using the Gemini model identifier already documented in this repository is:

```bash
python baselines/STALE/Evaluation/run_target_model.py --icds-path benchmark/meridian_depth4/meridian_depth4_depth_grid_evidence_only.json --output-path benchmark/meridian_depth4/gemini_updated_answers.json --model gemini-3.1-flash-lite --provider GEMINI --concurrency 1
```

This sends 12 requests. Omit `--enable-trim`: its current implementation may drop policy-bearing head or middle sessions and destroy the graph. For a three-request smoke test, use `meridian_depth4_evidence_only.json`. Run controls separately with `meridian_depth4_controls_evidence_only.json`. Switch paths into each variant directory for paired comparisons; use distinct output paths. Provider access and availability were not tested here.

Use the existing CUPMem configuration and local embedding model, also from the repository root:

```bash
PYTHONPATH=baselines python -m cup_mem.run_cup_mem --data-path benchmark/meridian_depth4/meridian_depth4_depth_grid_evidence_only.json --sample-index 0 --session-mode full --enable-debug-trace --output-root benchmark/meridian_depth4/cupmem_runs
```

Indices 0–3 select depths 1–4. Each invocation processes one full history and three queries; it resets memory, so separate depth runs repeat write costs. Use the one-row depth-4 file for an initial smoke test. **Always use `--session-mode full`**; `relevant_only` retains only the old/new pair and omits required policies, schedules and the drill. CUPMem reads its model/endpoint settings from the existing configuration; no memory method or baseline was changed.

Before interpreting results, inspect the profile immediately before O7 (or N0) to record whether C–F were actually stored, with usable date qualifiers. Then inspect post-update memory, retrieval evidence and final answers. Missing old extraction, stale-state invalidation, retrieval and action readout are different possible causes; this dataset revision establishes opportunities and scoring conditions, not which cause occurs.

Join each response to its variant's private gold by `uid`, then report `(scenario_id, variant_id, context_variant, target_depth/control_label, dimension)`. The default STALE judge was written around the `M_old`/`M_new` conflict and is not calibrated for these propagated action and unknown controls. Use the supplied gold criteria for manual scoring of this small pilot. An answer containing the right name but directing the action to the wrong entity fails. In unknown cases, qualified placeholders are acceptable; fabricated routing is not.

## Remaining limitations and optional patches

No runner patch is required to communicate synthetic time: the dated queries do so through the existing interfaces. The runner's `query_time` metadata remains ignored, and CUPMem has no explicit as-of parameter in `run_sample`'s query call. Correct reasoning about dates must be checked empirically; the offline tests establish forwarding, not temporal understanding.

If native metadata time support is later desired, the smallest STALE patch would prepend a date/time derived from `item['query_time']` to each query before both token estimation and `build_prompts`, unless already present. A more general, optional trim patch would protect all dependency-evidence indices instead of only the old/new pair. Neither proposal has been applied; the existing runner already had a user modification when this task began and its bytes were preserved.

This remains n=1, with a shared full graph at every query depth. It measures target dependency depth, not independently manipulated graph complexity. The existing nine short distractors were retained without adding long context; they have not passed STALE's semantic-conflict filter. No model-performance improvement is claimed. API/embedding configuration, actual extraction of old dependencies, empirical unknown handling, and an independent review of the v2 natural-language criteria remain untested.
