# Shared setup for the CM2 runners: import paths, CUP-Mem client switches, engine and LLM client construction.
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# CUP-Mem's LLM client reads these at import time:
#   JSON_MODE  server-side constrained JSON (Qwen3.5 otherwise emits malformed JSON now and then)
#   CACHE_ALL  cache every call on disk, so an interrupted sample resumes from where it stopped
#   DUMP_IO    keep each call's input and output in llm_calls.json (for reading traces)
os.environ.setdefault("CUPMEM_JSON_MODE", "1")
os.environ.setdefault("CUPMEM_CACHE_ALL", "1")
os.environ.setdefault("CUPMEM_DUMP_IO", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
sys.path.insert(0, str(HERE))  # the cup_mem/ and cm2/ copies in this folder come first

EMBED = Path(os.environ.get("CM2_EMBED", HERE / "cup_mem" / "models" / "all-MiniLM-L6-v2"))


def make_engine():
    from cm2 import CM2Engine
    if not EMBED.is_dir():
        raise SystemExit(f"embedding model not found at {EMBED}; see README.md (Setup)")
    return CM2Engine(llm=None, embedding_model_path=str(EMBED), embedding_device="cpu")


def make_llm(base_url, model, cache_dir):
    from cup_mem.run_cup_mem import build_llm_client
    return build_llm_client(model=model, api_key="EMPTY", base_url=base_url, cache_dir=Path(cache_dir))
