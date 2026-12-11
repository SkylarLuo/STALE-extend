# Dependency-Aware Memory Updates for Multi-Step Decisions

CMSC848N final project. A memory assistant has to notice when something it remembered stops being true, and to
follow that change through the facts that depend on it. We contribute:

- **CM2**, a memory pipeline that starts empty and lets the model build its own topics, links and change judgements.
  It uses no code guards, no fixed hint lists and no view of the whole memory at once.
- **A multi-hop benchmark**: responsibility-handoff scenarios where one change (who is responsible) decides four
  downstream values in turn, with matched no-update controls and 10 or 40 distractor sessions.
- Results on that benchmark and on **STALE** (arXiv:2605.06527), against CUP-Mem, Mem0, LightMem, A-Mem and a plain
  LLM that reads the whole history. Every system runs on the same local model, Qwen3.5-9B.

## Repository layout

| Folder | What |
|---|---|
| [`cm2/`](cm2/README.md) | **Our method.** CM2 code (frozen version of the reported runs), runners for STALE and the scenarios, graders, inputs, per-unit results and full tables |
| [`benchmark/data_generation/`](benchmark/data_generation/README.md) | **Our benchmark: how it is built.** Candidate generation, validation, distractor screening and sample assembly |
| [`benchmark/release/`](benchmark/release/README.md) | **Our benchmark: the data.** Scenario histories, private gold for grading, and the scenario baselines (append-only, latest-fact, evidence review) |
| [`benchmark/meridian_depth4/`](benchmark/meridian_depth4/README_meridian_depth4.md) | The hand-built Meridian depth-4 scenario and its validator (`v1/` holds the first version) |
| [`baselines/`](baselines/README.md) | The original STALE benchmark (data generation and judge) and the original CUP-Mem, unchanged |
| `legacy/` | Early notes, prompts and STALE subsets from the start of the project |

## Main results

Pass %, Qwen3.5-9B with thinking off for every memory call and for the plain LLM; judges with thinking on.
**Honest** = the final answer passes **and** the same question, asked just before the new evidence, still held the
old fact (a system that calls everything "changed" scores high on final pass but low on honest).

**STALE, 10 sessions** (120 units = 40 dev + 80 held-out):

| System | SR | PR | IPA | Overall | Honest overall |
|---|---|---|---|---|---|
| Plain LLM (full history) | 32 | 2 | 40 | 25 | 18 |
| CUP-Mem (original) | 82 | 82 | 54 | 73 | 26 |
| A-Mem | 32 | 5 | 44 | 27 | 24 |
| Mem0 | 52 | 33 | 48 | 44 | 29 |
| LightMem | 44 | 16 | 32 | 31 | 25 |
| **CM2** | 70 | 69 | 70 | **70** | **55** |

**Multi-hop scenarios, 26 held-out, 10 distractor sessions** (strict pass %, all 7 probes):

| System | Updated | No-update control |
|---|---|---|
| Plain LLM (full history) | 80 | 74 |
| CUP-Mem (original) | 7 | 8 |
| A-Mem | 79 | 85 |
| Mem0 | 0 | 7 |
| LightMem | 0 | 7 |
| **CM2** | 72 | 83 |

**Longer histories** (held-out; STALE at 50 sessions, scenarios' updated variant at 40 distractors):

| System | STALE 50: overall | honest | Scenarios d40: 26 held-out | all 30 |
|---|---|---|---|---|
| Plain LLM (full history) | 16.7 | 10.4 | 73.6 | 73.8 |
| CUP-Mem (original) | 68.3 | 12.9 | 6.6 | 6.2 |
| Mem0 | 34.6 | 19.2 | 0.0 | 1.4 |
| LightMem | 28.8 | 24.2 | 0.0 | 0.0 |
| **CM2** | 57.5 | **34.6** | 72.0 | 68.1 |

Per-probe (SR / PR / IPA), by-type (T1 / T2) and dev/held-out splits are in
[`cm2/results/tables.md`](cm2/results/tables.md). To reproduce or check the numbers, see [`cm2/README.md`](cm2/README.md)
(`python cm2/score.py --reported` recomputes them from the per-unit results without a GPU).

## Credits

STALE and CUP-Mem are from *STALE: Can LLM Agents Know When Their Memories Are No Longer Valid?*
([arXiv:2605.06527](https://arxiv.org/abs/2605.06527)); their code is kept unchanged in `baselines/` under its
original license ([`LICENSE`](LICENSE)).
