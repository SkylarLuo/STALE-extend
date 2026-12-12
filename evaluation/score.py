# Result tables (file reading only, no GPU).
#   python evaluation/score.py --reported                      # every table in the report, from results/*.jsonl
#   python evaluation/score.py --stale out/cm2_s10 out/plain_s10   # STALE tables for your own runs (after judge_stale.py)
#   python evaluation/score.py --multihop out/cm2_d10           # multi-hop tables for your own runs (after grade_multihop.py)
#   python evaluation/score.py --schema out/cupmem_s10 out/cupmem_A out/cupmem_B out/cupmem_empty   # schema table
#
# STALE: final pass = STALE's judge passes the answer. Honest pass = final pass AND the early reply (the same question,
#   asked just before the session with the new evidence, when the old fact is still true) was classified HOLDS.
#   A unit without an answer or an early label counts as a fail.
# Multi-hop: strict pass = belief correct, and for PR / IPA the requested draft (action) correct too. SR pools the four
#   SR probes (dim1 + three hops); Overall = mean of SR, PR and IPA; "all 7" = strict pass over all seven probes.
#   Rates are over graded probes ("graded" column; only the plain LLM's d10 no-update run has 14 ungraded probes).
import argparse
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
PROBES = ("SR", "PR", "IPA")
NAMES = {"plain": "Plain LLM (full history)", "cupmem": "CUP-Mem (original)", "amem": "A-Mem", "mem0": "Mem0",
         "lightmem": "LightMem", "cm2": "**CM2**"}
ORDER = ("plain", "amem", "mem0", "lightmem", "cupmem", "cm2")
jl = lambda p: [json.loads(l) for l in open(p)]
pc = lambda a, n: f"{100 * a / n:.0f}" if n else "–"


# ---------------------------------------------------------------- STALE
def stale_counts(rows):
    c = defaultdict(int)
    for r in rows:
        for p in PROBES:
            ok = bool(r["evaluated"] and r["pass"][p]); h = ok and r["early_label"].get(p) == "HOLDS"
            for g in ("all", r["type"]):
                c[(g, p, "n")] += 1; c[(g, p, "f")] += ok; c[(g, p, "h")] += h
                c[(g, "n")] += 1; c[(g, "f")] += ok; c[(g, "h")] += h
    return c


def fh(c, *k):
    return f"{pc(c[k + ('f',)], c[k + ('n',)])}/{pc(c[k + ('h',)], c[k + ('n',)])}"


def stale_table(rows, title, systems=ORDER):
    by = defaultdict(list)
    for r in rows: by[r["system"]].append(r)
    n = {t: len({r["uid"] for r in rows if r["type"] == t}) for t in ("T1", "T2")}
    print(f"### {title} (final / honest pass %; T1 n={n['T1']}, T2 n={n['T2']})\n")
    print("| System | T1 SR | T1 PR | T1 IPA | T1 overall | T2 SR | T2 PR | T2 IPA | T2 overall | **Overall** |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for s in systems:
        if s not in by: continue
        c = stale_counts(by[s])
        cells = [fh(c, t, p) for t in ("T1", "T2") for p in PROBES[:3]]
        print(f"| {NAMES.get(s, s)} | " + " | ".join(cells[:3]) + f" | {fh(c, 'T1')} | " + " | ".join(cells[3:])
              + f" | {fh(c, 'T2')} | **{fh(c, 'all')}** |")
    print()


def schema_table(rows):
    groups = json.load(open(ROOT / "data" / "stale" / "schema_groups.json"))  # uid -> schema half (A/B) holding its facts
    by = defaultdict(dict)
    for r in rows: by[r["system"]][r["uid"]] = r
    other = {"A": "B", "B": "A"}
    arms = (("Half: covered", lambda u: by[f"cupmem_schema_{groups[u]}"][u]),
            ("Half: not covered", lambda u: by[f"cupmem_schema_{other[groups[u]]}"][u]),
            ("Original", lambda u: by["cupmem"][u]), ("Empty start", lambda u: by["cupmem_empty"][u]))
    print("### CUP-Mem schema intervention, STALE 10 sessions (final / honest pass %)\n")
    print("| Configuration | Type I | Type II | Overall |\n|---|---|---|---|")
    for name, get in arms:
        c = stale_counts([get(u) for u in groups])
        print(f"| {name} | {fh(c, 'T1')} | {fh(c, 'T2')} | {fh(c, 'all')} |")
    print()


def curve_table(rows):
    print("### History length, 20 held-out STALE units (final pass %, mean of SR / PR / IPA)\n")
    systems = [s for s in ORDER if any(r["system"] == s for r in rows)]
    print("| Sessions | " + " | ".join(NAMES[s] + " SR / PR / IPA (all)" for s in systems) + " |")
    print("|---|" + "---|" * len(systems))
    for S in sorted({r["sessions"] for r in rows}):
        cells = []
        for s in systems:
            rs = [r for r in rows if r["system"] == s and r["sessions"] == S]; n = len(rs)
            v = [sum(r["pass"][p] for r in rs) for p in PROBES]
            cells.append(" / ".join(pc(x, n) for x in v) + f" ({pc(sum(v), 3 * n)})")
        print(f"| {S} | " + " | ".join(cells) + " |")
    print()


# ---------------------------------------------------------------- multi-hop
def strict(r):
    return bool(r.get("belief_pass")) and (r["type"] in ("SR", "retention") or bool(r.get("action_pass")))


def multihop_table(rows, title, scenarios=None, variants=("up", "nu"), systems=ORDER):
    rows = [r for r in rows if scenarios is None or r["scenario"] in scenarios]
    by = defaultdict(list)
    for r in rows: by[r["system"]].append(r)
    nsc = len({r["scenario"] for r in rows})
    print(f"### {title} ({nsc} scenarios; strict pass % of graded probes)\n")
    head = {"up": "Updated", "nu": "No-update"}
    print("| System | " + " | ".join(f"{head[v]}: SR | PR | IPA | Overall | Retention | all 7 | graded" for v in variants) + " |")
    print("|---|" + "---|---|---|---|---|---|---|" * len(variants))
    for s in systems:
        if s not in by: continue
        cells = []
        for v in variants:
            rs = [r for r in by[s] if r["variant"] == v]
            per = lambda labels: (sum(strict(r) for r in rs if r["probe"] in labels), sum(r["probe"] in labels for r in rs))
            sr, pr, ipa, ret = (per(("dim1_query", "sr_hop1_query", "sr_hop2_query", "sr_hop3_query")),
                                per(("dim2_query",)), per(("dim3_query",)), per(("retention_query",)))
            mean = sum(100 * a / b for a, b in (sr, pr, ipa)) / 3
            cells.append(f"{pc(*sr)} | {pc(*pr)} | {pc(*ipa)} | {mean:.0f} | {pc(*ret)} | {pc(sum(map(strict, rs)), len(rs))} | {len(rs)}/{7 * nsc}")
        print(f"| {NAMES.get(s, s)} | " + " | ".join(cells) + " |")
    print()


# ---------------------------------------------------------------- main
ap = argparse.ArgumentParser()
ap.add_argument("--reported", action="store_true", help="tables from results/*.jsonl")
ap.add_argument("--stale", nargs="*", default=[], help="run folders with grades.jsonl from evaluation/judge_stale.py")
ap.add_argument("--multihop", nargs="*", default=[], help="run folders with grades.jsonl from evaluation/grade_multihop.py")
ap.add_argument("--schema", nargs=4, metavar=("ORIGINAL", "HALF_A", "HALF_B", "EMPTY"),
                help="the four CUP-Mem STALE runs of the schema table (run folders, judged)")
a = ap.parse_args()

if a.reported:
    held = {p.name.split(".")[0] for p in (ROOT / "data" / "multihop" / "d10").glob("*_up.json")}
    s10 = jl(RES / "stale_s10.jsonl")
    print("## STALE\n")
    stale_table(s10, "STALE, 80 held-out units, 10 sessions")
    schema_table(s10)
    stale_table(jl(RES / "stale_s50.jsonl"), "STALE, 80 held-out units, 50 sessions")
    curve_table(jl(RES / "stale_curve20.jsonl"))
    print("## Multi-hop\n")
    multihop_table(jl(RES / "multihop_d40.jsonl"), "Multi-hop, 30 held-out scenarios, 40 distractor sessions (main)", None, ("up",))
    multihop_table(jl(RES / "multihop_d10.jsonl"), "Multi-hop, 10 distractor sessions, updated and no-update "
                   "(26 of the 30 scenarios: the four pilots were not run by every system at 10 distractors)", held)
for d in a.stale:
    if not (Path(d) / "grades.jsonl").exists():
        print(f"(skipped {d}: no grades.jsonl; run evaluation/judge_stale.py first)\n"); continue
    rows = [dict(r, system=Path(d).name) for r in jl(Path(d) / "grades.jsonl")]
    stale_table(rows, f"STALE, {Path(d).name}", (Path(d).name,))
if a.schema:
    rows = [dict(r, system=s) for d, s in zip(a.schema, ("cupmem", "cupmem_schema_A", "cupmem_schema_B", "cupmem_empty"))
            for r in jl(Path(d) / "grades.jsonl")]
    schema_table(rows)
for d in a.multihop:
    rows = [dict(r, system=Path(d).name) for f in sorted(Path(d).glob("grades*.jsonl")) for r in jl(f) if "belief_pass" in r]
    if not rows:
        print(f"(skipped {d}: no grades; run evaluation/grade_multihop.py first)\n"); continue
    multihop_table(rows, f"Multi-hop, {Path(d).name}", None, tuple(sorted({r["variant"] for r in rows}, reverse=True)),
                   (Path(d).name,))
