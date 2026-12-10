# CM2: redesigned memory pipeline (reproduction package)

CM2 rebuilds CUP-Mem's memory pipeline as one system. It starts from an empty memory. The model builds the structure
(topics, sub-topics, links with reasons) and does the reasoning about what changed. There are no code guards, no fixed
hint lists and no view of the whole memory at once. This folder holds the exact code of the reported runs (frozen
"v8"), the held-out inputs, the runners, the graders, and the per-unit results.

Everything runs on one local model, **Qwen3.5-9B** behind vLLM: the memory system, the scenario grader and the STALE
judge. This matches every other system in the comparison table.

## Results

Everything below uses one local model, Qwen3.5-9B, with thinking off for every memory call and for the plain LLM.
The judges use thinking on. Full tables, including by-type (T1 / T2) and per-probe honest scores, are in
[`results/tables.md`](results/tables.md).

**Honest score.** The three probes are also asked once just before the session with the new evidence. At that
point the old fact is still true, so a correct early reply holds it. Honest pass = final pass **and** an early reply
that held the old fact. A system that says "this probably changed" to every probe gets a high final score but a low
honest score.

**STALE, 10 sessions** (pass %; 120 units = 40 dev + 80 held-out; the held-out units were never inspected while
developing CM2):

| System | SR | PR | IPA | Overall | Honest overall | Held-out only: overall / honest |
|---|---|---|---|---|---|---|
| Plain LLM (full history) | 32 | 2 | 40 | 25 | 18 | 22 / 16 |
| CUP-Mem (original, from the STALE paper) | 82 | 82 | 54 | 73 | 26 | 75 / 28 |
| A-Mem | 32 | 5 | 44 | 27 | 24 | 27 / 24 |
| Mem0 | 52 | 33 | 48 | 44 | 29 | 42 / 25 |
| LightMem | 44 | 16 | 32 | 31 | 25 | 28 / 25 |
| **CM2** | 70 | 69 | 70 | **70** | **55** | **72 / 57** |

**Responsibility scenarios, held-out** (26 scenarios with ten distractor sessions, 364 probes per system; strict
pass %; *updated* = a handoff happened, *no-update* = the same history without it):

| System | Updated: SR | PR | IPA | all | No-update: SR | PR | IPA | all |
|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 97 | 4 | 69 | 80 | 75 | 83 | 38 | 74 |
| CUP-Mem (original) | 12 | 0 | 0 | 7 | 13 | 0 | 0 | 8 |
| A-Mem | 98 | 8 | 50 | 79 | 85 | 92 | 62 | 85 |
| Mem0 | 0 | 0 | 0 | 0 | 0 | 46 | 0 | 7 |
| LightMem | 0 | 0 | 0 | 0 | 0 | 50 | 0 | 7 |
| **CM2** | 75 | **35** | **73** | 72 | 79 | **100** | 65 | 83 |

The baselines from the scenario release (append-only, latest-fact, evidence review, review off) are in
`results/tables.md`. A-Mem, Mem0 and LightMem were run with their own library code, answering with STALE's plain prompt over
their top 10 memories (top 20 for LightMem, as in its own script); the runner for them is not part of this folder.

Known weaknesses: in 15 of 80 STALE units the old fact was said in passing inside a request and never stored; the
write-side judge sometimes marks a conditional rule as stale although only the fact it tests changed (see
[`OPEN_ISSUES.md`](OPEN_ISSUES.md)).

The honest-score early probe was run with a separate harness that is not included here; `run_stale.py` reproduces
the final scores. Check the reported CM2 numbers without a GPU:
```bash
python score.py --reported
```

## What is in this folder

| Path | What |
|---|---|
| `cm2/engine.py`, `cm2/prompts.py` | CM2 itself (frozen v8): memory, write steps W1–W10, question steps Q1–Q5 |
| `cup_mem/` | the CUP-Mem package CM2 imports (LLM client and embedding retriever), the exact copy used. It differs from `../cup_mem` in the client: server-side JSON mode, per-call cache and I/O log, and a text `response_format` option for the final reply |
| `STALE/Evaluation/` | STALE's judge (`full_eval_performance.py`), plus env options for a local thinking judge (sampling, timeout). The prompt is unchanged |
| `data/scenarios_d10_heldout/` | the 52 held-out samples: 26 scenarios × {`_up` updated, `_nu` no-update}, each with ten distractor sessions |
| `data/scenarios_dev/` | the 10 × 2 dev samples (no distractors) used while developing |
| `data/stale_holdout_s10.json` | the 80 held-out STALE units, each cut to the 10 sessions of the reported run (two evidence sessions plus 8 distractors from a fixed per-uid shuffle), with the fields the judge needs |
| `run_scenarios.py`, `grade_scenarios.py` | run CM2 on scenarios; grade against the scenario release's gold (`../teammate_release_v1/evaluation/gold`) |
| `run_stale.py` | run CM2 on STALE and judge with STALE's judge |
| `score.py` | tables from a run (`--stale`, `--scen`) or from `results/` (`--reported`) |
| `serve.sh` | the vLLM server settings of the reported runs |
| `results/` | per-unit results of the reported runs (answers, judge and grader verdicts), `tables.md` with all baselines, `LOG_cm2.md` (every version tried, why, and what was kept) |

## Setup

1. **Model server** (GPU; the reported runs used 2× RTX A5000 with `TP=2` and vllm 0.30.0):
   ```bash
   pip install vllm==0.30.0          # separate environment
   PORT=8000 TP=2 bash serve.sh      # serves Qwen/Qwen3.5-9B as "Qwen3.5-9B"
   ```
2. **Runner environment** (Python 3.10): `pip install -r requirements.txt`.
3. **Embedding model** for retrieval: put `sentence-transformers/all-MiniLM-L6-v2` at `cup_mem/models/all-MiniLM-L6-v2`,
   or point `CM2_EMBED` at it:
   ```bash
   huggingface-cli download sentence-transformers/all-MiniLM-L6-v2 --local-dir cup_mem/models/all-MiniLM-L6-v2
   ```
4. Run everything from this folder. The scenario scripts expect the scenario release at `../teammate_release_v1` (for `memory_eval` and the
   gold); change that with `--release` / `--gold`.

## Reproduce

```bash
# smoke test first (one scenario sample, one STALE unit, then grade and score; ~25 min)
python run_scenarios.py --port 8000 --inputs data/scenarios_dev --glob basalt_nu.json --tag smoke --workers 1
python run_stale.py --port 8000 --limit 1 --tag smoke_stale --workers 1

# held-out scenarios: 52 samples -> out/cm2_d10/, then grade and score
python run_scenarios.py --port 8000                      # add --shard 0/2 and 1/2 to split over two servers
python grade_scenarios.py --port 8000
python score.py --scen cm2_d10

# STALE holdout: 80 units -> out/cm2_hold/S10/
python run_stale.py --port 8000
python score.py --stale cm2_hold
```

Time on 2× A5000: the 52 scenario samples and the 80 STALE units together took about 2.5 h on two such servers,
with both runs sharing each server. Grading takes a few minutes. All scripts resume: rerunning skips finished
samples or units, and each sample's `.cache/` replays the calls it already made.

Expect some run-to-run variation. CM2's calls sample at T=0.7, and the judge and grader sample in thinking mode.
On STALE, repeated runs of other configs differed by about ±3 units of 80.

## How CM2 works (short)

- **Memory.** Topics and sub-topics that the model creates as it goes, each with a description and a dependency note.
  A fact has a kind (state / rule / record), the exact quote, and a status (current / stale / possibly changed).
  Stored links between places carry a reason, run both ways, and are capped at 5 per place; the model prunes when
  there are more.
- **Write, per session.** W1 extracts facts turn by turn, seeing what is already remembered. W2 places them. W3
  updates (ADD / REFINE / REPLACE / SAME). W4–W5 link them. W6 re-reads open references. W7 goes through the affected
  topics one by one (what each relies on, whether it changed). W8 nominates facts, W9 judges each one CHANGED /
  STILL_TRUE / UNCLEAR, and W10 passes changes along the links for up to 3 hops.
- **Answer, per question.** Q1 parses what the question gives, assumes and needs looked up. Q2 retrieves the hits,
  their whole sub-topic and linked places, and Q2b looks up more by place name (2 rounds). Q3 verifies what is true
  and applies now. Q4 picks an action (PROCEED / PROCEED_CORRECTED / FLAG). Q5 writes the reply.

`results/LOG_cm2.md` lists every version (v1–v10), what drove each change, the design principles, and why each change
was kept or reverted.
