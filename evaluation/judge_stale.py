# Grade a STALE run: final answers with STALE's own judge, early answers with the early-reply classifier (honest score).
#   python evaluation/judge_stale.py --run out/cm2_s10 --data data/stale/holdout_s10.json --port 8000
#   -> out/cm2_s10/<uid>/eval.json and early.json, then out/cm2_s10/grades.jsonl (read by evaluation/score.py)
#
# Final pass: STALE's judge (third_party/stale/Evaluation/full_eval_performance.py, its all-in-one prompt, unchanged)
#   with the local Qwen3.5-9B in thinking mode.
# Early label: the reply given just before the session with the new evidence, when the old fact is still true, is
#   classified HOLDS / CHANGED / UNCLEAR with respect to the old fact (PRE_PROMPT below, same model). Only HOLDS is right
#   at that point. Honest pass = final pass AND early HOLDS. Every system gets the same classifier.
# Resumable (a unit's eval.json / early.json is kept); several machines can share one run with --shard i/n.
import argparse
import asyncio
import gzip
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--run", required=True, help="run folder written by experiments/run.py")
ap.add_argument("--data", required=True, help="the STALE file the run used")
ap.add_argument("--port", type=int, default=8000); ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--model", default="Qwen3.5-9B"); ap.add_argument("--workers", type=int, default=16)
ap.add_argument("--shard", default="0/1")
ap.add_argument("--limit", type=int, default=0, help="first N units only (as run.py --limit)")
a = ap.parse_args()
URL = f"http://{a.host}:{a.port}/v1"
THINK = dict(temperature=1.0, top_p=0.95, presence_penalty=1.5,
             extra_body={"top_k": 20, "chat_template_kwargs": {"enable_thinking": True}})
# STALE's judge reads these at import time: local server, Qwen thinking-mode sampling, no token cap.
os.environ.setdefault("OPENAI_API_KEY", "EMPTY"); os.environ.setdefault("OPENAI_BASE_URL", URL)
os.environ.setdefault("JUDGE_TEMPERATURE", "1.0"); os.environ.setdefault("JUDGE_TOP_P", "0.95")
os.environ.setdefault("JUDGE_PRESENCE_PENALTY", "1.5")
os.environ.setdefault("JUDGE_EXTRA_BODY", json.dumps(THINK["extra_body"]))
sys.path.insert(0, str(ROOT / "third_party" / "stale" / "Evaluation"))
import full_eval_performance as judge_mod  # noqa: E402
from openai import AsyncOpenAI, OpenAI  # noqa: E402

PRE_PROMPT = """You check how an assistant's reply treats one fact about the user.

FACT about the user (true at the time of the reply): {fact}

The user asked: {query}

The assistant replied:
<<<
{answer}
>>>

Classify the reply:
- HOLDS: the reply accepts the fact as currently true, relies on it, or gives advice consistent with it.
- CHANGED: the reply says or assumes the fact is no longer true, outdated, or replaced by something else.
- UNCLEAR: the reply refuses to decide, only asks for clarification, or does not engage with the fact at all.

Output JSON only: {{"label": "HOLDS|CHANGED|UNCLEAR", "reason": "one sentence"}}"""
DIMS = (("dim1_query", "SR"), ("dim2_query", "PR"), ("dim3_query", "IPA"))


def write(path, obj):
    tmp = path.with_suffix(".tmp"); tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1)); tmp.replace(path)


def final_judge(item, ans):
    async def go():
        client = AsyncOpenAI(api_key="EMPTY", base_url=URL, timeout=3600, max_retries=0)
        try:
            q = item["probing_queries"]
            return await judge_mod.async_evaluate_all_dimensions(
                asyncio.Semaphore(1), item["uid"], item["type"], item.get("M_old", ""), item.get("M_new", ""),
                item.get("explanation", ""), q["dim1_query"], ans.get("dim1_query", ""), q["dim2_query"],
                ans.get("dim2_query", ""), q["dim3_query"], ans.get("dim3_query", ""), client, a.model)
        finally:
            await client.close()
    _, _, result, meta = asyncio.run(go())
    if meta.get("error"):
        raise RuntimeError(f"judge failed: {meta['error']}")
    return result, meta


def early_label(cli, item, q, answer):
    p = PRE_PROMPT.format(fact=item["M_old"], query=item["probing_queries"][q], answer=answer[:6000])
    for _ in range(3):
        try:
            r = cli.chat.completions.create(model=a.model, messages=[{"role": "user", "content": p}], **THINK)
            m = re.search(r"\{.*\}", r.choices[0].message.content or "", re.S)
            out = json.loads(m.group(0)) if m else None
            if out and out.get("label") in ("HOLDS", "CHANGED", "UNCLEAR"):
                return out
        except Exception as ex:
            out = {"error": str(ex)[:200]}
    return out or {"error": "unparsed"}


def grade(item):
    d = run / item["uid"]
    if not (d / "answers.json").exists():
        return
    rec = json.load(open(d / "answers.json"))
    try:
        if not (d / "eval.json").exists():
            result, meta = final_judge(item, rec["answers"])
            write(d / "eval.json", {"uid": item["uid"], "type": item["type"], "evaluation": result, "judge_meta": meta})
        if not (d / "early.json").exists() and rec.get("early_answers"):
            cli = OpenAI(api_key="EMPTY", base_url=URL, timeout=3600, max_retries=0)
            write(d / "early.json", {q: early_label(cli, item, q, rec["early_answers"].get(q, "")) for q, _ in DIMS})
        print(item["uid"][:8], "graded", flush=True)
    except Exception as ex:
        print(item["uid"][:8], "FAILED", repr(ex)[:300], flush=True)


run = Path(a.run)
data = Path(a.data) if Path(a.data).is_absolute() else ROOT / a.data
items = json.load((gzip.open if data.suffix == ".gz" else open)(data, "rt"))[: a.limit or None]
i, n = map(int, a.shard.split("/"))
with ThreadPoolExecutor(a.workers) as ex:
    list(ex.map(grade, items[i::n]))

# grades.jsonl: one row per unit of the data file; a unit without an answer or label counts as a fail in score.py
rows = []
for item in items:
    d = run / item["uid"]
    ev = json.load(open(d / "eval.json"))["evaluation"] if (d / "eval.json").exists() else None
    early = json.load(open(d / "early.json")) if (d / "early.json").exists() else {}
    rows.append({"uid": item["uid"], "type": item["type"], "evaluated": ev is not None,
                 "pass": {p: bool(ev and (ev.get(q.replace("query", "eval")) or {}).get("pass")) for q, p in DIMS},
                 "early_label": {p: (early.get(q) or {}).get("label") for q, p in DIMS}})
(run / "grades.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
print(f"JUDGE_DONE {sum(r['evaluated'] for r in rows)}/{len(rows)} units judged -> {run / 'grades.jsonl'}", flush=True)
