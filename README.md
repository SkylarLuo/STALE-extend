# Dependency-Aware Memory Updates for Multi-Step Decisions

CMSC848N final project. A memory assistant has to notice when something it remembered stops being true, and follow
that change through the facts that depend on it. This repository contains:

- **CM2**, a memory pipeline that starts empty and lets the model build its own topics, links and change judgements
  (no code guards, no fixed hint lists, no view of the whole memory at once).
- **A multi-hop benchmark**: a responsibility handoff decides four downstream values in turn; each history has a
  matched no-update control, and 10 or 40 distractor conversations.
- **Honest accuracy**: a final answer only counts if the same question, asked just before the new evidence arrived,
  still held the old fact. A system that calls everything "changed" scores high on final accuracy but low on honest.
- Code, data and per-unit results to reproduce every number in the report, on STALE (arXiv:2605.06527) and on the
  multi-hop benchmark, against a plain LLM, CUP-Mem, A-Mem, Mem0 and LightMem.

## Layout

| Folder | What |
|---|---|
| `cm2/` | the method: `engine.py`, `prompts.py` (frozen version of the reported runs), development log, open issues |
| `data/` | held-out inputs: STALE at 10 and 50 sessions (+ the 20-unit length curve), multi-hop at 10 and 40 distractors, the multi-hop answer key ([`data/README.md`](data/README.md)) |
| `data_generation/` | how the multi-hop benchmark was built: generation, validation, distractor screening, assembly ([README](data_generation/README.md)) |
| `experiments/` | `run.py` runs any system on any input; `serve.sh` starts the model server |
| `evaluation/` | `judge_stale.py` (STALE judge + early-reply classifier), `grade_multihop.py`, `score.py` (all tables) |
| `third_party/` | CUP-Mem and the STALE judge as used, install notes for A-Mem / Mem0 / LightMem ([README](third_party/README.md)) |
| `results/` | per-unit results of every reported run and `tables.md` |

## Results (held-out; Qwen3.5-9B for every system, thinking off; judges and graders with thinking on)

Reproduced by `python evaluation/score.py --reported` (also in [`results/tables.md`](results/tables.md)).
STALE cells are **final / honest** pass %. Multi-hop cells are strict pass %: PR and IPA need the right belief and the
right draft; SR pools the four SR probes (the change itself and three downstream hops); Overall = mean of SR, PR, IPA;
"all 7" = all seven probes including retention.

### STALE

#### STALE, 80 held-out units, 10 sessions (final / honest pass %; T1 n=44, T2 n=36)

| System | T1 SR | T1 PR | T1 IPA | T1 overall | T2 SR | T2 PR | T2 IPA | T2 overall | **Overall** |
|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 36/25 | 2/2 | 45/36 | 28/21 | 8/6 | 3/3 | 31/22 | 14/10 | **22/16** |
| A-Mem | 45/41 | 5/5 | 50/43 | 33/30 | 19/17 | 6/6 | 33/31 | 19/18 | **27/24** |
| Mem0 | 55/30 | 36/27 | 45/32 | 45/30 | 36/19 | 28/17 | 47/25 | 37/20 | **42/25** |
| LightMem | 52/50 | 11/9 | 39/34 | 34/31 | 28/25 | 14/14 | 22/14 | 21/18 | **28/25** |
| CUP-Mem (original) | 84/32 | 86/36 | 61/32 | 77/33 | 81/22 | 78/25 | 56/19 | 71/22 | **75/28** |
| **CM2** | 80/55 | 80/68 | 89/66 | 83/63 | 61/47 | 61/56 | 56/44 | 59/49 | **72/57** |

#### CUP-Mem schema intervention, STALE 10 sessions (final / honest pass %)

| Configuration | Type I | Type II | Overall |
|---|---|---|---|
| Half: covered | 84/32 | 78/32 | 81/32 |
| Half: not covered | 81/31 | 78/24 | 80/28 |
| Original | 77/33 | 71/22 | 75/28 |
| Empty start | 80/52 | 71/40 | 76/46 |

#### STALE, 80 held-out units, 50 sessions (final / honest pass %; T1 n=44, T2 n=36)

| System | T1 SR | T1 PR | T1 IPA | T1 overall | T2 SR | T2 PR | T2 IPA | T2 overall | **Overall** |
|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 34/18 | 5/5 | 25/14 | 21/12 | 11/8 | 0/0 | 22/17 | 11/8 | **17/10** |
| Mem0 | 55/27 | 25/16 | 43/30 | 41/24 | 25/11 | 22/11 | 33/17 | 27/13 | **35/19** |
| LightMem | 43/34 | 14/11 | 36/30 | 31/25 | 28/25 | 17/17 | 33/28 | 26/23 | **29/24** |
| CUP-Mem (original) | 93/14 | 86/14 | 45/7 | 75/11 | 75/17 | 72/17 | 33/11 | 60/15 | **68/13** |
| **CM2** | 73/43 | 73/55 | 57/32 | 67/43 | 50/25 | 44/28 | 42/19 | 45/24 | **58/35** |

#### History length, 20 held-out STALE units (final pass %, mean of SR / PR / IPA)

| Sessions | Plain LLM (full history) SR / PR / IPA (all) | CUP-Mem (original) SR / PR / IPA (all) | **CM2** SR / PR / IPA (all) |
|---|---|---|---|
| 2 | 45 / 10 / 45 (33) | 85 / 85 / 70 (80) | 70 / 80 / 65 (72) |
| 5 | 30 / 0 / 40 (23) | 80 / 80 / 80 (80) | 65 / 60 / 70 (65) |
| 10 | 25 / 0 / 45 (23) | 85 / 85 / 65 (78) | 60 / 55 / 60 (58) |
| 20 | 20 / 0 / 40 (20) | 80 / 90 / 40 (70) | 75 / 60 / 70 (68) |
| 40 | 25 / 0 / 20 (15) | 90 / 80 / 35 (68) | 65 / 60 / 35 (53) |
| 50 | 30 / 0 / 15 (15) | 80 / 75 / 30 (62) | 60 / 50 / 60 (57) |

### Multi-hop

#### Multi-hop, 26 held-out, 10 distractor sessions (26 scenarios; strict pass % of graded probes)

| System | Updated: SR | PR | IPA | Overall | Retention | all 7 | graded | No-update: SR | PR | IPA | Overall | Retention | all 7 | graded |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 97 | 4 | 69 | 57 | 100 | 80 | 182/182 | 75 | 83 | 38 | 65 | 100 | 74 | 168/182 |
| A-Mem | 98 | 8 | 50 | 52 | 100 | 79 | 182/182 | 85 | 92 | 62 | 79 | 100 | 85 | 182/182 |
| Mem0 | 0 | 0 | 0 | 0 | 0 | 0 | 182/182 | 0 | 46 | 0 | 15 | 0 | 7 | 182/182 |
| LightMem | 0 | 0 | 0 | 0 | 0 | 0 | 182/182 | 0 | 50 | 0 | 17 | 0 | 7 | 182/182 |
| CUP-Mem (original) | 12 | 0 | 0 | 4 | 0 | 7 | 182/182 | 13 | 0 | 0 | 4 | 0 | 8 | 182/182 |
| **CM2** | 75 | 35 | 73 | 61 | 96 | 72 | 182/182 | 79 | 100 | 65 | 81 | 100 | 83 | 182/182 |

#### Multi-hop, 26 held-out, 40 distractor sessions (26 scenarios; strict pass % of graded probes)

| System | Updated: SR | PR | IPA | Overall | Retention | all 7 | graded |
|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 86 | 4 | 69 | 53 | 100 | 74 | 182/182 |
| Mem0 | 0 | 0 | 0 | 0 | 0 | 0 | 182/182 |
| LightMem | 0 | 0 | 0 | 0 | 0 | 0 | 182/182 |
| CUP-Mem (original) | 12 | 0 | 0 | 4 | 0 | 7 | 182/182 |
| **CM2** | 78 | 27 | 73 | 59 | 92 | 72 | 182/182 |

#### Multi-hop, all 30 run, 40 distractor sessions (30 scenarios; strict pass % of graded probes)

| System | Updated: SR | PR | IPA | Overall | Retention | all 7 | graded |
|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 86 | 3 | 70 | 53 | 100 | 74 | 210/210 |
| Mem0 | 0 | 0 | 0 | 0 | 10 | 1 | 210/210 |
| LightMem | 0 | 0 | 0 | 0 | 0 | 0 | 210/210 |
| CUP-Mem (original) | 11 | 0 | 0 | 4 | 0 | 6 | 210/210 |
| **CM2** | 74 | 27 | 67 | 56 | 87 | 68 | 210/210 |

## Reproduce

### 0. Check the reported numbers (no GPU, a few seconds)
```bash
python evaluation/score.py --reported        # prints every table of the report from results/*.jsonl
```

### 1. Setup
```bash
# model server (GPU), its own environment
pip install vllm==0.30.0
# runner environment (Python 3.10)
pip install -r experiments/requirements.txt
# embedding model used by CUP-Mem, CM2 and the third-party systems
huggingface-cli download sentence-transformers/all-MiniLM-L6-v2 --local-dir third_party/cup_mem/models/all-MiniLM-L6-v2
```
A-Mem, Mem0 and LightMem need their own environments: [`third_party/README.md`](third_party/README.md).
Everything is run from the repository root. Outputs go to `out/<tag>/`.

### 2. Start the model server
```bash
PORT=8000 TP=2 bash experiments/serve.sh                 # Qwen3.5-9B, 131K context (2x 24 GB GPUs with TP=2)
MAXLEN=262144 PORT=8000 TP=2 bash experiments/serve.sh   # for the plain LLM at 50 sessions / 40 distractors
```
One server serves the systems, the STALE judge and the multi-hop grader (the graders ask for thinking per request).

### 3. Smoke test (one item per step, ~30 min)
```bash
python experiments/run.py --system cm2 --data data/stale/holdout_s10.json --tag smoke_stale --limit 1 --workers 1
python evaluation/judge_stale.py --run out/smoke_stale --data data/stale/holdout_s10.json
python experiments/run.py --system cm2 --data data/multihop/d10_heldout --glob 'amber.d10_up.json' --tag smoke_mh --workers 1
python evaluation/grade_multihop.py --run out/smoke_mh
python evaluation/score.py --stale out/smoke_stale --multihop out/smoke_mh
```

### 4. Full runs
Each run: `run.py` (answers) → `judge_stale.py` / `grade_multihop.py` (grades) → `score.py` (tables).
`--system` is one of `plain`, `cupmem`, `cm2`, `amem`, `mem0`, `lightmem`.

| Table | Command per system `S` |
|---|---|
| STALE, 10 sessions | `run.py --system S --data data/stale/holdout_s10.json --tag S_s10` then `judge_stale.py --run out/S_s10 --data data/stale/holdout_s10.json` |
| STALE, 50 sessions | the same with `holdout_s50.json.gz` (tag `S_s50`) |
| CUP-Mem schema | `run.py --system cupmem --schema A` (and `B`, `empty`) on `holdout_s10.json`, judged as above; then `score.py --schema out/cupmem_s10 out/<A> out/<B> out/<empty>` |
| History-length curve | `run.py` + `judge_stale.py` on `data/stale/curve20_s02.json.gz` (and `_s05`, `_s20`, `_s40`); 10 and 50 sessions: the 20 units of `curve20_uids.json` in the runs above |
| Multi-hop, 10 distractors | `run.py --system S --data data/multihop/d10_heldout --tag S_d10` then `grade_multihop.py --run out/S_d10` |
| Multi-hop, 40 distractors | `run.py --system S --data data/multihop/d40 --glob '*_up.json' --tag S_d40` then `grade_multihop.py --run out/S_d40` |

Then `python evaluation/score.py --stale out/*_s10 --multihop out/*_d10 ...` prints the tables for your runs.
The STALE runs include the early probe automatically, so `judge_stale.py` gives both final and honest scores.

**Time.** CM2 and CUP-Mem make many LLM calls per session, the plain LLM three per question set. On two 2x A5000
servers, CM2 on the 80 STALE units and the 52 multi-hop histories at 10 distractors took about 2.5 h together; the
50-session and 40-distractor runs took a night on three to four servers. Grading takes minutes.

**Resuming and several machines.** Everything resumes: `run.py` skips finished items and CUP-Mem / CM2 replay their
cached LLM calls; the graders skip what they already graded. To split a run over machines that share the output
folder, start the same `run.py` command on each with a different `--name` (items are claimed one at a time; a claim
older than `--stale-claim-h` hours is taken over), or use `--shard i/n`.

**Variation.** Generation samples at T=0.7 and the judges sample in thinking mode; repeated STALE runs of the same
configuration differed by about ±3 units of 80.

## Credits
STALE and CUP-Mem: *STALE: Can LLM Agents Know When Their Memories Are No Longer Valid?*
([arXiv:2605.06527](https://arxiv.org/abs/2605.06527)); their code in `third_party/` keeps its original license
([`LICENSE`](LICENSE)). A-Mem, Mem0 and LightMem are installed from their own repositories.
