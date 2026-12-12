# Shared setup for the runners: import paths, model server, the systems (plain LLM, CUP-Mem, CM2), and output helpers.
#
# Every system runs on one local model (Qwen3.5-9B behind vLLM, see serve.sh) with thinking off and the same sampling
# (T=0.7, top_p=0.8, top_k=20). CUP-Mem and CM2 use CUP-Mem's LLM client, which caches every call per sample
# (<sample>/.cache), so an interrupted run resumes where it stopped.
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
# CUP-Mem's client reads these at import time: server-side JSON mode, cache every call, keep each call's I/O.
os.environ.setdefault("CUPMEM_JSON_MODE", "1")
os.environ.setdefault("CUPMEM_CACHE_ALL", "1")
os.environ.setdefault("CUPMEM_DUMP_IO", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
# The early probe (honest score): CUP-Mem and CM2 ask the probes once more just before the session with the new
# evidence, read-only (CUPMEM_LOOP=pre_probe); the plain LLM gets the history cut at that point.
os.environ.setdefault("CUPMEM_LOOP", "pre_probe")
for p in (ROOT, ROOT / "third_party", ROOT / "third_party" / "stale" / "Evaluation", DATA / "multihop"):
    sys.path.insert(0, str(p))

EMBED = Path(os.environ.get("EMBED_MODEL", ROOT / "third_party" / "cup_mem" / "models" / "all-MiniLM-L6-v2"))
NO_THINK = dict(temperature=0.7, top_p=0.8, presence_penalty=0.0,
                extra_body={"top_k": 20, "chat_template_kwargs": {"enable_thinking": False}})


def base_url(host, port):
    return f"http://{host}:{port}/v1"


def make_engine(system, schema=""):
    """system: cm2 | cupmem.  schema (CUP-Mem only): '' original | A / B one half of its schema | empty (no schema)."""
    if not EMBED.is_dir():
        raise SystemExit(f"embedding model not found at {EMBED}; see README (Setup)")
    if system == "cm2":
        from cm2 import CM2Engine
        return CM2Engine(llm=None, embedding_model_path=str(EMBED), embedding_device="cpu")
    for k in ("CUPMEM_DYNAMIC_SCHEMA", "CUPMEM_SCHEMA_MODE", "CUPMEM_SCHEMA_GROUP"):
        os.environ.pop(k, None)
    if schema in ("A", "B"):
        os.environ["CUPMEM_SCHEMA_GROUP"] = schema
    elif schema == "empty":
        os.environ.update(CUPMEM_DYNAMIC_SCHEMA="1", CUPMEM_SCHEMA_MODE="empty")
    from cup_mem import CupMemEngine, PipelineThresholds, TraceConfig
    return CupMemEngine(llm=None, embedding_model_path=str(EMBED), embedding_device="cpu",
                        thresholds=PipelineThresholds(), trace_config=TraceConfig())


def make_llm(url, model, cache_dir):
    from cup_mem.run_cup_mem import build_llm_client
    return build_llm_client(model=model, api_key="EMPTY", base_url=url, cache_dir=Path(cache_dir))


def run_memory(engine, llm, item):
    """Write every session into an empty memory, then answer the probes. -> (answers, early answers, trace)."""
    engine.llm = llm
    trace = engine.run_sample(item, sample_index=0, session_mode="full")
    answers = {k: v.get("answer", {}).get("answer", "") for k, v in trace.get("query_logs", {}).items()}
    early = {k: v.get("answer", "") for k, v in (trace.get("pre_invalidation_probes") or {}).items()}
    return answers, early, trace


def ask_plain(client, model, sessions, timestamps, questions):
    """Plain LLM: the whole history in context, STALE's plain-LLM prompt, one call per question, no token cap."""
    from run_target_model import build_prompts, format_haystack
    history = format_haystack(sessions, timestamps)
    out = {}
    for label, q in questions.items():
        sys_p, user_p = build_prompts(history, q, "dim3_query" if label == "dim3_query" else "dim1_query")
        r = client.chat.completions.create(model=model, messages=[{"role": "system", "content": sys_p},
                                                                  {"role": "user", "content": user_p}], **NO_THINK)
        if r.choices[0].finish_reason == "length":
            raise RuntimeError(f"answer truncated for {label}")
        out[label] = r.choices[0].message.content or ""
    return out


def write_json(path, obj):
    tmp = Path(path).with_suffix(".tmp"); tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1)); tmp.replace(path)
