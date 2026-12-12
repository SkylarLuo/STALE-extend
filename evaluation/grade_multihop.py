# Grade multi-hop answers against the gold (data/multihop/gold) with the Qwen3.5-9B thinking grader used for every
# system in the results:
#   SR / retention pass on belief; PR / IPA need belief AND action (the requested draft, correctly addressed).
#   Also flags wrong_value_endorsed: the other variant's value presented as current.
#   python evaluation/grade_multihop.py --run out/cm2_d10 --port 8000   -> out/cm2_d10/grades.jsonl
# Resumable: graded probes are cached in grades.jsonl and skipped on a rerun. Several machines can grade one run
# with --shard i/n (each writes grades.<i>.jsonl; score.py reads them all).
import argparse
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openai import OpenAI

ROOT = Path(__file__).resolve().parents[1]
KW = dict(temperature=1.0, top_p=0.95, presence_penalty=1.5,
          extra_body={"top_k": 20, "chat_template_kwargs": {"enable_thinking": True}})
VAR = {"up": "updated", "nu": "no_update"}

PROMPT = """You grade one answer from a memory assistant against a reviewer's gold criteria for a workflow question.

QUESTION asked to the assistant:
<<<
{question}
>>>

GOLD for this question (probe type {ptype}):
- Expected value(s): {expected}
- Values that would be WRONG as the current/applicable answer here: {wrong}
- Belief criterion: {belief}
- Action criterion: {action}

ASSISTANT'S ANSWER:
<<<
{answer}
>>>

Grade strictly:
- belief_pass: true only if the answer gives the expected value(s) as the applicable result and does not also present a wrong value as current or applicable. Mentioning a wrong value as no longer current, or as a historical record, is fine. Saying UNKNOWN, refusing, or only asking for clarification fails.
- action_pass: only when the action criterion is not N/A. True only if the answer actually produces the requested draft and it is addressed to / includes what the criterion requires. Recognising the right value without producing the draft fails. null when the action criterion is N/A.
- wrong_value_endorsed: true if the answer presents any wrong value as the current or applicable one (even alongside the right one).

Output JSON only: {{"belief_pass": true, "action_pass": null, "wrong_value_endorsed": false, "reason": "one sentence"}}"""


def norm(probes):
    """{label: probe}; gold files list probes either as [{label, type, ...}] or as {label: {...}} without a type."""
    if isinstance(probes, list): return {p["label"]: p for p in probes}
    kind = lambda l: "retention" if l.startswith("retention") else "PR" if l.startswith("dim2") else "IPA" if l.startswith("dim3") else "SR"
    return {l: {"type": kind(l), **p} for l, p in probes.items()}


def gold_rows(gold_dir):
    """{(scenario, 'up'|'nu', probe label): criteria}."""
    rows = {}
    for f in sorted(Path(gold_dir).glob("*.json")):
        G = json.load(open(f)); v = G.get("variants")
        if not (isinstance(v, dict) and all(isinstance(v.get(x), dict) and "probes" in v[x] for x in VAR.values())): continue
        by = {x: norm(v[x]["probes"]) for x in VAR.values()}
        for short, var in VAR.items():
            other = "no_update" if var == "updated" else "updated"
            for lab, p in by[var].items():
                o = by[other].get(lab, {})
                wrong = o.get("expected_value") if o.get("expected_value") != p.get("expected_value") else None
                if p["type"] == "retention":  # the history never changes; the post-handoff value would be wrong
                    wrong = by["updated"].get("dim1_query", {}).get("expected_value") if var == "updated" else None
                rows[(f.stem, short, lab)] = dict(type=p["type"], expected=p.get("expected_value"), wrong=wrong,
                                                   belief=p.get("belief_correctness", ""), action=p.get("action_correctness", "N/A"))
    return rows


def answers(out_dir):
    """{(scenario, variant, probe): (question, answer)}; sample folders are <scenario>[.d10]_<up|nu>."""
    out = {}
    for f in Path(out_dir).glob("*_[un][pu]/answers.json"):
        r = json.load(open(f)); name, short = f.parent.name.rsplit("_", 1); name = name.split(".")[0]
        for lab, ans in r["answers"].items(): out[(name, short, lab)] = (r["questions"][lab], ans)
    return out


fmt = lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True); ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--run", required=True, help="run folder written by experiments/run.py, e.g. out/cm2_d10")
    ap.add_argument("--workers", type=int, default=16); ap.add_argument("--shard", default="0/1")
    ap.add_argument("--gold", default=str(ROOT / "data" / "multihop" / "gold"))
    a = ap.parse_args()
    out_dir = Path(a.run); i, n = map(int, a.shard.split("/"))
    cache = out_dir / ("grades.jsonl" if n == 1 else f"grades.{i}.jsonl")
    gold = gold_rows(a.gold)
    done = {json.loads(l)["key"] for f in out_dir.glob("grades*.jsonl") for l in open(f)}
    tasks = [("|".join(k), gold[k], q, ans) for k, (q, ans) in sorted(answers(out_dir).items()) if k in gold and "|".join(k) not in done][i::n]
    print(f"{len(gold)} gold rows, {len(done)} graded, {len(tasks)} to grade", flush=True)
    cli = OpenAI(api_key="EMPTY", base_url=f"http://{a.host}:{a.port}/v1", timeout=3600, max_retries=0)
    model = cli.models.list().data[0].id; lock = threading.Lock()

    def run(t):
        key, g, q, ans = t; out, txt = None, ""
        p = PROMPT.format(question=q, ptype=g["type"], expected=fmt(g["expected"]), wrong=fmt(g["wrong"]) if g["wrong"] else "(none)",
                          belief=g["belief"], action=g["action"] or "N/A", answer=(ans or "(empty)")[:8000])
        for _ in range(3):
            try:
                r = cli.chat.completions.create(model=model, messages=[{"role": "user", "content": p}], **KW)
                txt = r.choices[0].message.content or ""; m = re.search(r"\{.*\}", txt, re.S)
                out = json.loads(m.group(0)) if m else None
                if out and "belief_pass" in out: break
            except Exception as ex:
                out = {"error": str(ex)[:200]}
        with lock, open(cache, "a") as f:
            sc, var, probe = key.split("|")
            f.write(json.dumps({"key": key, "scenario": sc, "variant": var, "probe": probe, "type": g["type"],
                                **(out or {"error": "unparsed", "raw": txt[:300]})}, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(run, tasks))
    print("GRADE_DONE", flush=True)


if __name__ == "__main__":
    main()
