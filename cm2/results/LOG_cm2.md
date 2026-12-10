# CM2 iteration log

CM2 = the whole redesigned memory pipeline (write W1-W11, question Q1-Q5) in `STALE/cm2/`.
Kept versions are frozen as packages (`STALE/cm2v5/`, ...); `CM2_PKG=<pkg>` selects one in both runners.
Prompt/engine snapshots of every version: `repro/logs/cm2_v<N>_{prompts,engine}.py`.

## Protocol
- Dev sets: STALE `loop/uids_dev.json` (40 units, 4 sessions; earlier rounds used the first 20) and
  scenarios `merge/inputs/scen00_dev` (10 scenarios x up/nu, no distractors).
- Scores: `python3 dev/score.py <tag>` (STALE SR/PR/IPA by T1/T2; scenario pass rate by probe type, up/nu),
  `python3 dev/write_rate.py <tag>` (STALE write side, no judge: old evidence fact marked changed),
  `dev/stale_stages.py <tag>` (per-unit chain). Scenario grading: `merge/grade_scen.py --systems <tag>`.
- Unchanged prompts replay from the previous run's cache (`--seed-from`, `--seed-cache`), so a change is compared
  on the same write-side outputs where they do not depend on it.
- One STALE unit = 2.5 points at n=40; versions swing about 5-10 points from noise alone.

## What drives each change
Every change comes from reading the traces of failed cases and following them along the chain
stated in the conversation -> extracted -> placed -> updated / invalidated -> linked -> retrieved -> verified ->
answered. The stage where most failures first break is the one to change next.
- v2: extraction (empty extraction for facts mentioned inside requests).
- v3: question side (refusing a draft because the question's own new situation is not in memory).
- v4-v7: update / invalidation (implicit cross-topic changes missed; STALE T1 ~90, T2 ~70).
- v8: retrieval (scenario chains lose their middle links).

## Principles
1. Fixes are plain, subject-neutral prompt changes, or structure the LLM proposes (topics, notes, links with
   reasons, open references). No code guards, no whole-memory view, no fixed hint lists or domain examples, no
   thinking on/off as a lever.
2. Trust the LLM to reason about hidden relationships between categories, and give it the structure to do it. What
   has helped so far: make it go item by item (turn by turn, topic by topic) instead of one global answer, and pass
   each stage's reasoning on to the next.
3. Every version is tested end to end on both STALE and the scenarios. A fix for one must not hurt the other too much.
4. Decide on enough data: 40 STALE units plus the judge-free write-side rate, and the scenario grades.
5. The benchmarks are not built perfectly, so scores are evidence, not the only criterion. Prefer the change that is
   better motivated and explained, and logically sound, over one that scores a little higher but could be challenged
   easily or has a logical weakness (for example a fix that only works for one benchmark's phrasing). Keep a change
   when its target stage improves for a reason that can be explained and neither benchmark drops much; otherwise
   revert it.

## Versions (STALE SR/PR/IPA; scenario = all-probe pass rate)
| ver | tag | based on | change | STALE | scenario | status |
|---|---|---|---|---|---|---|
| v1 | dev_cm2 | design | whole pipeline | 55/55/45 (n=20) | 1 sample ok | base |
| v2 | dev_cm2b | v1 | W1 sees current topics, turns as text, per-turn "states" then facts | 85/85/70 (n=20) | 62% (plain LLM 86, old CUP-Mem 19) | kept |
| v3 | dev_cm2c | v2 | Q1 separates given vs assumed; Q3 lists applies_now; Q4/Q5 use them, no FLAG for a new situation | 90/80/80 (n=20) | - | kept |
| v4 | dev_cm2d | v3 | W7 goes topic by topic (relies_on, changed) | 85/70/70 (n=20) | - | kept in v5 (unproven) |
| v5 | dev_cm2e | v4 | W7 reasons passed to W8 | 80/80/85 (n=40), write 78% | 67% | reference, frozen as cm2v5 |
| v6 | dev_cm2f | v5 | W7/W9 reverse test ("would the new info be likely if still true?") | 75/80/78 (n=40), write 75% | - | reverted |
| v7 | dev_cm2g | v6 | W1b implied facts stored as entries | 78/80/70 (n=40), write 65%, 4-5x slower | - | reverted |
| v8 | dev_cm2i | v5 | Q2b iterative lookup (place names + phrases, 2 rounds); W4 sees sub-topics; link expansion includes linked sub-topics of hit topics | 78/80/78 (n=40), write 78% (same write side) | 81% (v5: 67%; SR 88/78 vs 65/65, IPA 70/80 vs 40/60 up/nu) | kept, frozen as cm2final |
| v9 | dev_cm2j | v8 | W7 first writes `situation_now` (what the new info shows/implies), then checks topics | 80/82/78 (n=40), write 78%: the same 14/22 T2 units caught | - | reverted: no effect; T2 misses identical across 3 W7 wordings (v4/v6/v9), likely the model's limit in this step |

## Open failure modes
- STALE T2 (implicit change across topics): write side catches ~64%; e.g. "bark scorpion driven indoors by dry heat"
  vs "lives in Portland", "opted into company dental plan" vs "independent contractor".
- Scenarios (v2): chain middle links not retrieved (data_governance: custodian -> profile -> vault -> keyset -> officer;
  vault mappings stored but not retrieved), no-update chain questions UNRESOLVED.

## Overnight plan (agreed 2026-12-03 00:30; automate until 11:00)
- until ~03:00: dev iterations (v8 and at most one or two more), both benchmarks each.
- ~03:00: freeze the best version (package `cm2final`) and run the formal tests, comparable to `merge/out/loop_final.md`:
  scenarios = 26 held-out d10 scenarios (`merge/inputs/scen10_rest`, 52 samples; baselines: plain LLM, original
  CUP-Mem, report config, night-loop config, scenario-release baselines), STALE = 80-unit holdout (`loop/uids_hold.json`) at 10 sessions.
- grade, then write the shareable report by ~10:30. GPUs: 8697951/8697956 until ~07:37, 8701571/8701572 07:38-11:00;
  released as soon as the work is done.

## Decision (2026-12-03 02:28)
v8 chosen for the formal tests (package `STALE/cm2final`, identical to `logs/cm2_v8_*`). Scenario dev +14 points over v5,
from the retrieval change it targets (chain questions now find the middle links); STALE within noise (IPA -3 units of 40,
same write side). Formal runs: `dev/formal.sh` on both slots from 02:28 -> `merge/out/cm2final_d10/`,
`dev/runs/cm2final_hold/`. Slow tails in dev came from hung requests (600/1200/2400 s client timeouts, then retry),
not long outputs.

## Formal STALE holdout (cm2final = v8; 80 units, 10 sessions; done 05:08)
SR 57 / PR 57 / IPA 59 of 80 (T1 35/35/39 of 44, T2 22/22/20 of 36). Earlier CUP-Mem configs on the same units:
neutral base 65-69/64-66/53-55 (2 runs), cv2 67-69/70/61-62 (2 runs), night pre_ev 67/67/64, night final 58/58/61.
Write side: old fact marked changed 62% (T1 31/44, T2 19/36); the old-evidence session gave no facts in 15/80 units
(dev: 1/40), while only 26 of all 800 sessions were empty. Trace: W1 writes the statement in `states` ("The user is
currently reorganizing their digital file structure") but leaves `facts` empty; the prompt never tells it to turn
each `states` statement into a fact. Not fixed on the holdout (it would no longer be held out).
| v10 | dev_cm2k | v8 | W1: "turn each statement you wrote in `states` into a fact" | 60/48/62 (n=40), write 62% (T1 12/18, T2 13/22) | stopped | reverted: much worse; same fact count (42 vs 43/unit) but some requests stored as facts ("The user is asking for ..."), `states` mixes requests with statements |

## Formal scenarios (cm2final = v8; 26 held-out d10 scenarios, 52 samples, all 182+182 probes graded; done 05:57)
all-probe strict pass: updated 72 (SR 75, PR 35, IPA 73, retention 96; SR wrong 8), no-update 83 (79/100/65/100; SR wrong 6).
Night loop 52 / 70, plain LLM 80 / 69, best scenario-release baseline 34 / 86. Tables: `dev/formal_cm2final.md` (`dev/report_cm2.py`).
STALE honest stand-in (`dev/early_cm2.py`): old fact marked changed before the new evidence in 4/80 units -> 54/54/56.
Report page: https://claude.ai/artifact/6CkUKYx6xctvV1V9MCFxfq
