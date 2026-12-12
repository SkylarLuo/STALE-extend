# Run CM2 on the responsibility scenarios: each sample's sessions are written to an empty memory, then every probe is
# asked as its Probe.model_query() text (the same question the scenario release's baselines get; no gold is read).
#   python run_scenarios.py --port 8000                                   # 52 held-out d10 samples -> out/cm2_d10/
#   python run_scenarios.py --port 8000 --inputs ../data/multihop/d40 --glob "*_up.json" --tag cm2_d40
# Output per sample: out/<tag>/<sample>/answers.json, trace.json (memory and every step), llm_calls.json, .cache/.
# Rerunning skips finished samples and replays cached calls of unfinished ones.
import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import HERE, make_engine, make_llm

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--model", default="Qwen3.5-9B", help="served model name")
ap.add_argument("--inputs", default="../data/multihop/d10_heldout", help="relative to this folder")
ap.add_argument("--tag", default="cm2_d10", help="output folder under out/")
ap.add_argument("--glob", default="*.json")
ap.add_argument("--workers", type=int, default=14, help="samples run in parallel (each is a sequential chain of calls)")
ap.add_argument("--shard", default="0/1", help="i/n: run every n-th sample from the i-th (split one run over servers)")
ap.add_argument("--release", default=str(HERE.parent / "baselines" / "scenario_methods"), help="scenario release (for memory_eval)")
a = ap.parse_args()
sys.path.insert(0, a.release)
from memory_eval.data import public_sample  # noqa: E402

BASE_URL = f"http://{a.host}:{a.port}/v1"
OUT = HERE / "out" / a.tag


def main():
    i, n = map(int, a.shard.split("/"))
    samples = sorted((HERE / a.inputs).glob(a.glob))[i::n]
    todo = [s for s in samples if not (OUT / s.stem / "answers.json").exists()]
    print(f"{len(samples)} samples, {len(todo)} to run -> {OUT}", flush=True)
    engines = [make_engine() for _ in range(min(a.workers, max(len(todo), 1)))]
    lock = threading.Lock(); free = list(range(len(engines))); failed = []

    def run(s):
        with lock: wid = free.pop()
        try:
            raw = json.load(open(s))
            q = {p.label: p.model_query() for p in public_sample(raw, raw.get("naive_timezone")).probes}
            d = OUT / s.stem; d.mkdir(parents=True, exist_ok=True); t = time.time()
            eng = engines[wid]; eng.llm = make_llm(BASE_URL, a.model, d / ".cache")
            item = dict(raw, probing_queries=q, relevant_session_index=raw.get("relevant_session_index", []))
            trace = eng.run_sample(item, sample_index=0, session_mode="full")
            (d / "llm_calls.json").write_text(json.dumps(eng.llm.get_call_records(), ensure_ascii=False))
            (d / "trace.json").write_text(json.dumps(trace, ensure_ascii=False))
            ans = {k: v.get("answer", {}).get("answer", "") for k, v in trace.get("query_logs", {}).items()}
            (d / "answers.json").write_text(json.dumps({"uid": raw["uid"], "system": "cm2", "questions": q, "answers": ans,
                                                        "gen_s": round(time.time() - t, 1)}, ensure_ascii=False, indent=1))
            print(s.stem, "done", flush=True)
        except Exception as ex:
            failed.append(s.stem); print(s.stem, "FAILED", repr(ex)[:300], flush=True)
        finally:
            with lock: free.append(wid)

    with ThreadPoolExecutor(len(engines)) as ex:
        list(ex.map(run, todo))
    print(f"DONE failed={len(failed)} {failed}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
