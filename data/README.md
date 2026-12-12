# Data

Only held-out data is included (nothing here was looked at while developing CM2).

## STALE (`stale/`)
Units from STALE (arXiv:2605.06527, `T1_T2_400_FULL.json`), each cut to a fixed number of sessions: the two evidence
sessions plus the first distractors of a fixed per-unit shuffle (seeded by the uid), so shorter cuts are nested in
longer ones. Each unit keeps the fields STALE's judge needs (`M_old`, `M_new`, `explanation`, `probing_queries`, ...).

| File | What |
|---|---|
| `holdout_s10.json` | 80 held-out units (44 Type I, 36 Type II), 10 sessions |
| `holdout_s50.json.gz` | the same 80 units, 50 sessions |
| `curve20_s{02,05,20,40}.json.gz`, `curve20_uids.json` | 20 of those units at 2 / 5 / 20 / 40 sessions (10 and 50 are in the files above) |
| `schema_groups.json` | per unit, which half of CUP-Mem's schema (A or B) holds its facts (schema experiment) |

## Multi-hop (`multihop/`)
Responsibility-handoff histories: eight evidence sessions (scope, the original owner, four rules, a completed event,
the handoff) plus screened distractor conversations; the no-update control (`_nu`) drops the handoff session. Seven
probes per history (four SR, PR, IPA, retention). Built with `data_generation/`.

| Path | What |
|---|---|
| `d10/` | 26 of the 30 held-out scenarios (all but the pilots) × {`_up` updated, `_nu` no-update}, 10 distractors |
| `d40/` | the 30 held-out scenarios (26 generated + the four hand-built pilots acceptance, field, meridian, purchase) × {up, nu}, 40 distractors; the main multi-hop result (updated variant) |
| `gold/` | the answer key for the 30 scenarios, one file per scenario (expected values and grading criteria per probe); read only by the grader. The four pilots were converted to this layout by `data_generation/pilot_gold/convert_pilot_gold.py` |

The 20 scenarios used while developing CM2 are not included. The pilots are not in `d10/` because not every system
was run on their 10-distractor histories.
| `loader.py` | reads one history and builds the question text every system is asked |
