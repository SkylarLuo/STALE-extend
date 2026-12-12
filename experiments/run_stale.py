# Run CM2 on the STALE holdout and judge it with STALE's own judge (STALE/Evaluation/full_eval_performance.py,
# all-in-one prompt), using the local Qwen3.5-9B in thinking mode as the judge.
# ../data/stale/holdout_s10.json = the 80 held-out units, each cut to 10 sessions (the two evidence sessions plus 8
# distractors from a fixed per-uid shuffle), exactly the haystacks of the reported run. ../data/stale/holdout_s50.json.gz =
# the same 80 units cut to 50 sessions by the same rule (the first 48 distractors of the same shuffle, so S10 is nested in S50).
#   python run_stale.py --port 8000 --data ../data/stale/holdout_s50.json.gz --tag cm2_s50
#   python run_stale.py --port 8000 [--tag cm2_hold] [--workers 12] [--limit N]
# Output per unit: out/<tag>/S<sessions>/<uid>/summary.json, trace.json, llm_calls.json, eval.json. Rerunning skips judged units.
import argparse
import asyncio
import gzip
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from common import HERE, make_engine, make_llm

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--model", default="Qwen3.5-9B", help="served model name (also the judge)")
ap.add_argument("--data", default="../data/stale/holdout_s10.json", help="relative to this folder")
ap.add_argument("--tag", default="cm2_hold")
ap.add_argument("--workers", type=int, default=12)
ap.add_argument("--limit", type=int, default=0)
a = ap.parse_args()
BASE_URL = f"http://{a.host}:{a.port}/v1"
# STALE's judge reads these at import time: local server, Qwen thinking-mode sampling (greedy decoding loops), no token cap.
os.environ.setdefault("OPENAI_API_KEY", "EMPTY")
os.environ.setdefault("OPENAI_BASE_URL", BASE_URL)
os.environ.setdefault("JUDGE_TEMPERATURE", "1.0")
os.environ.setdefault("JUDGE_TOP_P", "0.95")
os.environ.setdefault("JUDGE_PRESENCE_PENALTY", "1.5")
os.environ.setdefault("JUDGE_EXTRA_BODY", json.dumps({"top_k": 20, "chat_template_kwargs": {"enable_thinking": True}}))
sys.path.insert(0, str(HERE / "STALE" / "Evaluation"))
import full_eval_performance as judge_mod  # noqa: E402
from openai import AsyncOpenAI  # noqa: E402

ITEMS = json.load((gzip.open if a.data.endswith(".gz") else open)(HERE / a.data, "rt"))[: a.limit or None]
OUT = HERE / "out" / a.tag / f"S{len(ITEMS[0]['haystack_session'])}"  # S10 or S50


def judge(item, ans):
    async def _run():
        client = AsyncOpenAI(api_key="EMPTY", base_url=BASE_URL, timeout=3600, max_retries=0)
        try:
            q = item["probing_queries"]
            return await judge_mod.async_evaluate_all_dimensions(
                asyncio.Semaphore(1), item["uid"], item["type"], item.get("M_old", ""), item.get("M_new", ""),
                item.get("explanation", ""), q["dim1_query"], ans.get("dim1_query", ""), q["dim2_query"],
                ans.get("dim2_query", ""), q["dim3_query"], ans.get("dim3_query", ""), client, a.model)
        finally:
            await client.close()
    _, _, result, meta = asyncio.run(_run())
    if meta.get("error"): raise RuntimeError(f"judge failed: {meta['error']}")
    return result, meta


def write(path, obj):
    tmp = path.with_suffix(".tmp"); tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1)); tmp.replace(path)


def main():
    items = ITEMS
    todo = [it for it in items if not (OUT / it["uid"] / "eval.json").exists()]
    print(f"{len(items)} units, {len(todo)} to run -> {OUT}", flush=True)
    engines = [make_engine() for _ in range(min(a.workers, max(len(todo), 1)))]
    lock = threading.Lock(); free = list(range(len(engines))); failed = []

    def run(it):
        with lock: wid = free.pop()
        uid = it["uid"]; d = OUT / uid; d.mkdir(parents=True, exist_ok=True)
        try:
            if (d / "summary.json").exists():  # generated earlier, only the judge is missing
                summary = json.load(open(d / "summary.json"))
            else:
                eng = engines[wid]; eng.llm = make_llm(BASE_URL, a.model, d / ".cache"); t = time.time()
                trace = eng.run_sample(it, sample_index=0, session_mode="full")
                summary = {"uid": uid, "type": it["type"], "relevant_session_index": it["relevant_session_index"],
                           "answers": {k: v.get("answer", {}).get("answer", "") for k, v in trace.get("query_logs", {}).items()},
                           "verdicts": {k: v.get("verdict", {}).get("status", "") for k, v in trace.get("query_logs", {}).items()},
                           "gen_s": round(time.time() - t, 1)}
                write(d / "trace.json", trace); write(d / "llm_calls.json", eng.llm.get_call_records())
                write(d / "summary.json", summary)  # written last: marks generation complete
            result, meta = judge(it, summary["answers"])
            write(d / "eval.json", {"uid": uid, "type": it["type"], "S": 10, "evaluation": result, "judge_meta": meta})
            ok = [bool(result[f"dim{k}_eval"]["pass"]) for k in (1, 2, 3)]
            print(uid[:8], it["type"], "SR/PR/IPA pass", ok, flush=True)
        except Exception as ex:
            failed.append(uid); print(uid[:8], "FAILED", repr(ex)[:300], flush=True)
        finally:
            with lock: free.append(wid)

    with ThreadPoolExecutor(len(engines)) as ex:
        list(ex.map(run, todo))
    print(f"DONE failed={len(failed)}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
