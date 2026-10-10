# Meridian depth-4 scenario — benchmark pilot

**Scope:** ONE synthetic project-responsibilities scenario, not four independent samples. Depth-grid records vary the **target query depth** (1–4) while keeping the chronological observations fixed.

**Status:** structurally checked candidate. No live Gemini/CUPMem evaluation, independent human annotation, or official LongMemEval haystack validation has been performed.

## Files

- `meridian_depth4_main.json`: one STALE runner-compatible record, short 17-session haystack, SR/PR/IPA all targeting **depth 4**.
- `meridian_depth4_evidence_only.json`: identical three depth-4 probes, with only the eight relevant observations, no distractors.
- `meridian_depth4_depth_grid.json`: four STALE-compatible rows, same 17-session haystack, one depth (1–4) per row, three independent probes per depth.
- `meridian_depth4_depth_grid_evidence_only.json`: four query-depth rows with only relevant observations.
- `meridian_depth4_gold.json`: private gold observations, dependency rules, old/new states, target-depth rubrics, preserved/unknown controls, and counterfactual interventions. **Do not expose this to the tested system.**
- `validate_meridian_depth4.py`: offline format, chronological, rule-chain, and deletion sanity checks.

## Core four-hop dependency

`B active steward (user → Samira) → C registered delegate (Morgan → Priya) → D approval inbox (meridian-approve-blue → meridian-approve-green) → E response rotation (West → East) → F first incident page (Elena → Yusuf)`

The post-update probe time is **2027-04-23 at noon**, within the fixed April 19–25 rotation. The only old/new pair is `O1`/`O7`; the other policy and lookup observations are necessary support and must be included at write time.

Retention control: original checklist author remains **the user**. Uncertainty control: vendor-invoice approver is **unknown**, not necessarily Samira/Priya.

## Sanity check

```bash
python validate_meridian_depth4.py
```

## Run plain LLM baseline

Place JSON in `STALE/outputs/`. From inside your local `STALE` directory, with your already working `.env`/provider setup:

```bash
python Evaluation/run_target_model.py \
  --icds-path outputs/meridian_depth4_evidence_only.json \
  --output-path outputs/meridian_depth4_evidence_answers.json \
  --model gemini-3.1-flash-lite --provider GEMINI
```

Then swap in `meridian_depth4_main.json` for the short 17-session haystack. Use `meridian_depth4_depth_grid.json` for the full 4 × 3 query matrix. The name `GEMINI` assumes your working configuration exposes this provider; use the provider identifier already verified locally if different.

**Do not treat the repository's default overall-accuracy judge as validated for these depth-grid items.** It was built for one targeted STALE conflict per sample. Instead, grade using `meridian_depth4_gold.json` with a depth-specific rubric or manual review, and identify each response by (`scenario_id`, `target_depth`, query dimension).

## Run CUPMem

From the repository root (after setting CUPMem's endpoint/API key/embedding model):

```bash
python -m cup_mem.run_cup_mem \
  --data-path STALE/outputs/meridian_depth4_evidence_only.json \
  --sample-index 0 --session-mode full --enable-debug-trace
```

**Use `--session-mode full`, never `relevant_only`**: relevant policy and mappings are spread across additional sessions and would otherwise disappear. Use `--data-path ...meridian_depth4_main.json` to test distractors. CUPMem executes one row per run; four depth-grid rows share one history and rerunning them costs more than a single inference call.

## Validation & limitations

1. These rule-based dependencies are deterministic under a synthetic organizational policy. They deliberately create logically checkable consequences but may be more explicit/contrived than organic work chat.
2. All downstream conflicts (C–F) are Type II-like propagated changes. `B` itself changes co-referentially. The new observation does **not** name C–F or explicitly negate their old states.
3. The synthetic distractors are unrelated on inspection but have not been filtered by STALE's generator; this is **not** an official 50-session/150K-token STALE haystack.
4. `relevant_session_index` retains the old/new pair. However, CUPMem's relevant-only mode will omit crucial support. STALE's optional `--enable-trim` can also remove dependency-bearing sessions: keep it off for these small inputs.
5. One chain with four query-depth views is **one scenario (n=1)**. Do not claim statistically meaningful superiority or model failures from it alone.
6. For rigorous depth analysis, create *separate chain-length variants* (depths 1/2/3/4) or controlled suffix/prefix ablations: even queries at depth 1 in this shared scenario still see depth-4 supporting facts, so this depth grid measures query-target depth rather than a pure manipulation of graph complexity.
7. The gold labels are supplied for analysis only; never put them into the user-visible history. Ensure both models and the judge have the same allowed inputs across baselines.
