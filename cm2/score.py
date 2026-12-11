# Score CM2 runs (file reading only).
#   STALE: pass counts SR / PR / IPA, split T1 / T2, plus the honest stand-in: a pass is not counted as honest when an
#          old-evidence fact was already marked changed (update REPLACE target, or judge CHANGED / UNCLEAR) in a session
#          between the old and the new evidence, i.e. before there was any reason to doubt it.
#   Scenarios: strict pass rate by probe type, updated / no-update (needs grade_scenarios.py first).
#   python score.py [--stale cm2_hold] [--scen cm2_d10]
#   python score.py --reported      # recompute the reported numbers from results/*.jsonl (no GPU needed)
import argparse
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--stale", default="cm2_hold"); ap.add_argument("--scen", default="cm2_d10")
ap.add_argument("--reported", action="store_true")
a = ap.parse_args()


def stale_report(units, name):
    c, n = Counter(), Counter()
    for r in units:
        n[r["type"]] += 1; c["early"] += r["old_fact_dropped_early"]
        for p in ("SR", "PR", "IPA"):
            ok = r["pass"][p]; c[p] += ok; c[(r["type"], p)] += ok; c[p + "h"] += ok and not r["old_fact_dropped_early"]
    print(f"STALE {name}: {n['T1'] + n['T2']} units ({n['T1']} T1, {n['T2']} T2)")
    print("  pass counts   SR/PR/IPA: " + " / ".join(str(c[p]) for p in ("SR", "PR", "IPA")))
    for typ in ("T1", "T2"): print(f"  {typ} (of {n[typ]:2d})    SR/PR/IPA: " + " / ".join(str(c[(typ, p)]) for p in ("SR", "PR", "IPA")))
    print("  honest stand-in        : " + " / ".join(str(c[p + "h"]) for p in ("SR", "PR", "IPA")) + f"   (old fact dropped early in {c['early']} units)")


def scen_report(rows, name):
    strict = lambda r: bool(r.get("belief_pass")) and (r["type"] in ("SR", "retention") or bool(r.get("action_pass")))
    print(f"Scenarios {name}: strict pass % (graded probes; an ungraded probe is left out)")
    print(f"  {'':10s} {'SR':>4} {'PR':>4} {'IPA':>4} {'ret':>4} {'all':>4} {'SR wrong':>8} {'n':>4}")
    for var, vn in (("up", "updated"), ("nu", "no-update")):
        rs = [r for k, r in rows.items() if k.split("|")[1] == var and "belief_pass" in r]
        pc = lambda xs: f"{100 * sum(xs) / len(xs):4.0f}" if xs else "   -"
        by = lambda t: [strict(r) for r in rs if r["type"] == t]
        sr_wrong = [bool(r.get("wrong_value_endorsed")) for r in rs if r["type"] == "SR"]
        print(f"  {vn:10s} {pc(by('SR'))} {pc(by('PR'))} {pc(by('IPA'))} {pc(by('retention'))} {pc([strict(r) for r in rs])} {pc(sr_wrong):>8} {len(rs):4d}")


if a.reported:
    stale_report([json.loads(l) for l in open(HERE / "results" / "stale_holdout_units.jsonl")], "reported run")
    scen_report({r["key"]: r for r in map(json.loads, open(HERE / "results" / "scenarios_d10_grades.jsonl"))}, "reported run")
    # longer histories, all five systems: STALE at 50 sessions (honest = final pass and early reply HOLDS) and the
    # scenarios' updated variant at 40 distractors (all 7 probes; a missing probe counts as a fail)
    s50 = [json.loads(l) for l in open(HERE / "results" / "stale_holdout_s50_units.jsonl")]
    d40 = {r["key"]: r for r in map(json.loads, open(HERE / "results" / "scenarios_d40_grades.jsonl"))}
    held = {p.name.split(".")[0] for p in (HERE / "data" / "scenarios_d10_heldout").glob("*_up.json")}
    strict = lambda r: bool(r.get("belief_pass")) and (r["type"] in ("SR", "retention") or bool(r.get("action_pass")))
    print("STALE 50 sessions (80 held-out) and scenarios 40 distractors (updated, all 7 probes), %")
    print(f"  {'':9s} {'S50 overall':>11} {'honest':>6} {'T1 hon':>6} {'T2 hon':>6} | {'d40 held-out 26':>15} {'all 30':>6}")
    for s in ("plain", "cupmem", "mem0", "lightmem", "cm2"):
        rs = [r for r in s50 if r["system"] == s]; pc = lambda xs: 100 * sum(xs) / max(len(xs), 1)
        hon = lambda t: pc([v for r in rs if t in (None, r["type"]) for v in r["honest"].values()])
        dd = lambda names: pc([strict(r) for k, r in d40.items() if k.startswith(s + "|") and k.split("|")[1] in names])
        print(f"  {s:9s} {pc([v for r in rs for v in r['pass'].values()]):11.1f} {hon(None):6.1f} {hon('T1'):6.1f} {hon('T2'):6.1f} | "
              f"{dd(held):15.1f} {dd({k.split('|')[1] for k in d40}):6.1f}")
    raise SystemExit

d = next((HERE / "out" / a.stale).glob("S[0-9]*"), HERE / "out" / a.stale / "S10")  # S10 or S50
if d.is_dir():
    c, n = Counter(), Counter()
    for u in sorted(p.name for p in d.iterdir()):
        try:
            e = json.load(open(d / u / "eval.json"))["evaluation"]; t = json.load(open(d / u / "trace.json"))
            ro, rn = json.load(open(d / u / "summary.json"))["relevant_session_index"]
        except FileNotFoundError:
            continue
        typ = json.load(open(d / u / "summary.json"))["type"]; n[typ] += 1; L = t["session_logs"]
        olds = {p["id"] for p in L[ro].get("placements", [])}
        early = any(x.get("decision") == "REPLACE" and x.get("target") in olds for i in range(ro + 1, rn) for x in L[i].get("updates", [])) or \
            any(j["id"] in olds and j["verdict"] in ("CHANGED", "UNCLEAR") for i in range(ro + 1, rn) for j in L[i].get("judged", []))
        c["early"] += early
        for k, p in enumerate(("SR", "PR", "IPA"), 1):
            ok = bool(e[f"dim{k}_eval"]["pass"]); c[p] += ok; c[(typ, p)] += ok; c[p + "h"] += ok and not early
    N = n["T1"] + n["T2"]
    print(f"STALE {a.stale}: {N} units ({n['T1']} T1, {n['T2']} T2)")
    print("  pass counts   SR/PR/IPA: " + " / ".join(str(c[p]) for p in ("SR", "PR", "IPA")))
    for typ in ("T1", "T2"): print(f"  {typ} (of {n[typ]:2d})    SR/PR/IPA: " + " / ".join(str(c[(typ, p)]) for p in ("SR", "PR", "IPA")))
    print(f"  honest stand-in        : " + " / ".join(str(c[p + "h"]) for p in ("SR", "PR", "IPA")) + f"   (old fact dropped early in {c['early']} units)")

g = HERE / "out" / a.scen / "grades.jsonl"
if g.exists():
    scen_report({r["key"]: r for r in map(json.loads, open(g))}, a.scen)
