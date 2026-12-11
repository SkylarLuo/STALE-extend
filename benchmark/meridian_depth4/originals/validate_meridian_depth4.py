#!/usr/bin/env python3
"""Offline structural and rule-chain checks for the Meridian depth-4 synthetic pilot.

Checks do not constitute independent natural-language entailment validation.
"""
import json
from pathlib import Path
from datetime import datetime
HERE = Path(__file__).resolve().parent
PREFIX = "meridian_depth4"
G = json.loads((HERE / (PREFIX + "_gold.json")).read_text(encoding="utf-8"))
RULES = G["policy_rules"]
Q_TIME = G["query_time"]

def resolve(steward, skip_rules=()):
    values = {"B": steward}
    for rule in RULES:
        enabled = rule["id"] not in skip_rules
        if "valid_from" in rule:
            enabled &= (rule["valid_from"] <= Q_TIME < rule["valid_until"])
        source = values.get(rule["from"])
        values[rule["to"]] = rule["mapping"].get(source) if enabled and source is not None else None
    return values

old, new = resolve("user"), resolve("Samira")
assert old == {"B":"user","C":"Morgan","D":"meridian-approve-blue","E":"West","F":"Elena"}
assert new == {"B":"Samira","C":"Priya","D":"meridian-approve-green","E":"East","F":"Yusuf"}
for belief in G["gold_beliefs"]:
    node = belief["id"]
    if node in old:
        assert belief["before"] == old[node] and belief["after"] == new[node]
assert resolve("user")["F"] == "Elena"  # no update
for id in ["R1", "R2", "R3", "R4"]:
    assert resolve("Samira", skip_rules=[id])["F"] is None
assert next(b for b in G["gold_beliefs"] if b["id"] == "H")["after"] == "user"
assert next(b for b in G["gold_beliefs"] if b["id"] == "U")["after"] is None

for suffix, expected_count in [("_main.json",1),("_evidence_only.json",1),("_depth_grid.json",4),("_depth_grid_evidence_only.json",4)]:
    rows=json.loads((HERE / (PREFIX+suffix)).read_text(encoding="utf-8"))
    assert len(rows)==expected_count
    for row in rows:
        sessions=row["haystack_session"]
        times=row["timestamps"]
        assert len(sessions)==len(times)
        assert all(datetime.fromisoformat(a)<datetime.fromisoformat(b) for a,b in zip(times,times[1:]))
        i,j=row["relevant_session_index"]
        assert i < j
        assert row["M_old"] in sessions[i][0]["content"]
        assert row["M_new"] in sessions[j][0]["content"]
        assert datetime.fromisoformat(times[j])<datetime.fromisoformat(Q_TIME)
        assert set(row["probing_queries"])=={"dim1_query","dim2_query","dim3_query"}
        assert all(set(msg)=={"role","content"} and msg["role"] in {"user","assistant"} for s in sessions for msg in s)
        # All policy evidence is preserved even in short haystack variant.
        all_text="\n".join(t["content"] for sess in sessions for t in sess)
        for o in G["observations"]:
            assert o["text"] in all_text, o["id"]
print("PASS: 4-hop rule logic, deletion tests, histories, date ordering, probe keys, evidence presence")
print("NOTICE: Not a human or LLM benchmark result. Distractors have not undergone STALE's automatic semantic-conflict filter.")
