# Third-party code

| Path | What | Changes |
|---|---|---|
| `cup_mem/` | CUP-Mem from the STALE repository (arXiv:2605.06527), the copy all reported runs used | client: server-side JSON mode, per-call cache and I/O log; opt-in switches read from the environment: `CUPMEM_LOOP=pre_probe` (early probe), `CUPMEM_SCHEMA_GROUP=A/B` (half schema), `CUPMEM_SCHEMA_MODE=empty` (no schema). With none set it is the original pipeline |
| `stale/Evaluation/full_eval_performance.py`, `judge_prompts.py` | STALE's judge | judge prompt unchanged; env options for a local thinking judge (sampling, timeout) |
| `stale/Evaluation/run_target_model.py` | STALE's plain-LLM prompt (`format_haystack`, `build_prompts`) | none |
| `stale/Generation/clients.py` | STALE's API client factory (imported by the judge) | none |

## A-Mem, Mem0, LightMem (installed separately, used unchanged by `experiments/extmem.py`)

Versions of the reported runs (Python 3.11, CPU torch is enough; the LLM is the vLLM server):

| System | Install |
|---|---|
| A-Mem | `pip install git+https://github.com/WujiangXu/A-mem-sys@f303dfc71e07bdc787f4bc135d4cea328ae30e99` (package `agentic-memory` 0.0.1) |
| Mem0 | `pip install mem0ai==0.1.118 qdrant-client==1.20.0 sentence-transformers==5.1.1` |
| LightMem | `git clone https://github.com/zjunlp/LightMem && git -C LightMem checkout 80211869f55e9c2276a7e7f564356d6cb03b7d8c && pip install -e LightMem llmlingua==0.2.2` (own environment; it pins different versions) plus the model `microsoft/llmlingua-2-bert-base-multilingual-cased-meetingbank` (path in `LLMLINGUA_MODEL`) |

All three use the same MiniLM embedding model as CUP-Mem and CM2 (`EMBED_MODEL`).
