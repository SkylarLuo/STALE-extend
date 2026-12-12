# Run one system on one benchmark input and save its answers.
#
#   python experiments/run.py --system cm2 --data data/stale/holdout_s10.json --tag cm2_s10 --port 8000
#   python experiments/run.py --system plain --data data/multihop/d10 --tag plain_d10 --port 8000
#
# --system  plain | cupmem | cm2 | amem | mem0 | lightmem
# --data    a STALE file (list of units, .json or .json.gz) or a multi-hop folder (one JSON per history)
# --schema  CUP-Mem only: A / B (half of its schema) or empty (no schema); default the original schema
# Output    out/<tag>/<unit or sample>/answers.json  {uid, system, questions, answers, early_answers}
#           (+ trace.json, llm_calls.json and .cache/ for CUP-Mem and CM2; memory.json for A-Mem / Mem0 / LightMem)
#
# STALE units get the early probe (the honest score): the same three questions are asked once more just before the
# session with the new evidence. Multi-hop samples do not (their score is the final answers only).
#
# Resuming and several machines: a finished item (answers.json) is skipped; CUP-Mem / CM2 replay their cached calls
# for an unfinished one; A-Mem / Mem0 / LightMem restart it from an empty memory (their stores are not resumable).
# Several processes, on one or more machines sharing the output folder, can run the same command with different
# --name values: each item is claimed (<item>/.claim) before it starts, and a claim older than --stale-claim-h hours
# (a machine that died) is taken over. --shard i/n splits the items statically instead.
import argparse
import gzip
import json
import multiprocessing as mp
import os
import shutil
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import common as C

ap = argparse.ArgumentParser()
ap.add_argument("--system", required=True, choices=["plain", "cupmem", "cm2", "amem", "mem0", "lightmem"])
ap.add_argument("--data", required=True, help="STALE file (.json / .json.gz) or multi-hop folder")
ap.add_argument("--glob", default="*.json", help="multi-hop: which files of the folder (e.g. '*_up.json')")
ap.add_argument("--tag", required=True, help="output folder: out/<tag>")
ap.add_argument("--schema", default="", choices=["", "A", "B", "empty"], help="CUP-Mem schema variant")
ap.add_argument("--port", type=int, default=8000); ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--model", default="Qwen3.5-9B", help="served model name")
ap.add_argument("--workers", type=int, default=8)
ap.add_argument("--limit", type=int, default=0, help="first N items only (smoke test)")
ap.add_argument("--shard", default="0/1", help="i/n: run every n-th item from the i-th")
ap.add_argument("--name", default="", help="process name; enables claims so several processes share one run")
ap.add_argument("--stale-claim-h", type=float, default=10.0)
a = ap.parse_args()
URL = C.base_url(a.host, a.port)
OUT = C.ROOT / "out" / a.tag


def load_items():
    """-> [(item name, record, {label: question})]."""
    p = Path(a.data) if Path(a.data).is_absolute() else C.ROOT / a.data
    if p.is_dir():  # multi-hop: one history per file; no early probe
        from loader import load
        items = []
        for f in sorted(p.glob(a.glob)):
            raw, q = load(f)
            items.append((f.stem, dict(raw, relevant_session_index=[]), q))
        return items
    units = json.load((gzip.open if p.suffix == ".gz" else open)(p, "rt"))
    return [(u["uid"], u, dict(u["probing_queries"])) for u in units]


def claim(d):
    """True if this process may run item folder d (always, without --name). The claim file is created atomically."""
    if not a.name:
        return True
    c = d / ".claim"; d.mkdir(parents=True, exist_ok=True)
    if (d / "answers.json").exists():
        return False
    if c.exists():
        try: who, ts = c.read_text().split()
        except ValueError: who, ts = "", "0"
        if who != a.name and time.time() - float(ts) < a.stale_claim_h * 3600:
            return False  # another live process has it
        c.unlink(missing_ok=True)  # ours from before a restart, or a dead process's
    try: fd = os.open(c, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError: return False
    os.write(fd, f"{a.name} {time.time()}".encode()); os.close(fd)
    return True


def save(d, item, q, answers, early, t0, extra=None):
    C.write_json(d / "answers.json", {"uid": item["uid"], "system": a.system, "schema": a.schema, "questions": q,
                                      "answers": answers, "early_answers": early, "gen_s": round(time.time() - t0, 1),
                                      **(extra or {})})
    (d / ".claim").unlink(missing_ok=True)


# ---------------------------------------------------------------- plain LLM, CUP-Mem, CM2 (threads)
def run_threads(todo):
    from openai import OpenAI
    engines = [C.make_engine(a.system, a.schema) if a.system != "plain" else None for _ in range(a.workers)]
    free = list(range(a.workers)); failed = []

    def one(job):
        name, item, q = job; d = OUT / name
        if not claim(d): return
        with LOCK: wid = free.pop()
        try:
            d.mkdir(parents=True, exist_ok=True); t0 = time.time()
            if a.system == "plain":
                cli = OpenAI(api_key="EMPTY", base_url=URL, timeout=7200, max_retries=0)
                ans = C.ask_plain(cli, a.model, item["haystack_session"], item.get("timestamps", []), q)
                rsi = item.get("relevant_session_index") or []
                early = C.ask_plain(cli, a.model, item["haystack_session"][:rsi[1]], item.get("timestamps", [])[:rsi[1]], q) \
                    if len(rsi) > 1 else {}
                save(d, item, q, ans, early, t0)
            else:
                llm = C.make_llm(URL, a.model, d / ".cache")
                ans, early, trace = C.run_memory(engines[wid], llm, dict(item, probing_queries=q))
                C.write_json(d / "trace.json", trace); C.write_json(d / "llm_calls.json", llm.get_call_records())
                save(d, item, q, ans, early, t0)
            print(name, "done", flush=True)
        except Exception as ex:
            failed.append(name); print(name, "FAILED", repr(ex)[:300], flush=True)
        finally:
            with LOCK: free.append(wid)

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(one, todo))
    return failed


# ---------------------------------------------------------------- A-Mem, Mem0, LightMem (one process per item)
def run_extmem(job):
    name, item, q, out, system, url, model = job
    import extmem  # noqa: E402  (in the worker process; the libraries keep global state)
    d = Path(out) / name
    d.mkdir(parents=True, exist_ok=True)
    if not claim(d):
        return name, "claimed elsewhere"
    for f in d.iterdir():  # unfinished before: its memory store is partial, start again from an empty memory
        if f.name != ".claim":
            shutil.rmtree(f) if f.is_dir() else f.unlink()
    t0 = time.time()
    try:
        os.environ.update(OPENAI_BASE_URL=url, OPENAI_API_KEY="EMPTY")
        mem = extmem.SYSTEMS[system](d, model)
        ans, early = extmem.run_item(mem, item, q, model)
        json.dump(mem.dump(), open(d / "memory.json", "w"), ensure_ascii=False, indent=1, default=str)
        save(d, item, q, {k: v["answer"] for k, v in ans.items()}, {k: v["answer"] for k, v in early.items()}, t0,
             {"retrieved": {k: v["retrieved"] for k, v in ans.items()}})
        return name, "done"
    except Exception:
        (d / "error.txt").write_text(traceback.format_exc())
        return name, "FAILED " + traceback.format_exc().strip().splitlines()[-1][:200]


LOCK = threading.Lock()

if __name__ == "__main__":
    items = load_items()[: a.limit or None]
    i, n = map(int, a.shard.split("/")); items = items[i::n]
    todo = [it for it in items if not (OUT / it[0] / "answers.json").exists()]
    print(f"{a.system}: {len(items)} items, {len(todo)} to run -> {OUT}", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    if a.system in ("amem", "mem0", "lightmem"):
        jobs = [(nm, it, q, str(OUT), a.system, URL, a.model) for nm, it, q in todo]
        bad = 0
        with mp.get_context("spawn").Pool(a.workers, maxtasksperchild=1) as pool:
            for nm, status in pool.imap_unordered(run_extmem, jobs):
                print(nm, status, flush=True); bad += status.startswith("FAILED")
        raise SystemExit(1 if bad else 0)
    raise SystemExit(1 if run_threads(todo) else 0)
