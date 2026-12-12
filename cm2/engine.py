# CM2: the redesigned memory pipeline as one system (design shown 2026-12-02; see prompts.py).
# Memory: topic -> sub-topic (LLM-built from empty, each topic with a description and a dependency note);
# entries with kind (state/rule/record), quote, status (current / stale / possibly changed);
# stored links between topics or sub-topics, with reasons (both directions, at most 5 per place);
# open references (things an entry depends on that were not mentioned yet).
# Write, once per conversation: W1 extract, W2 place, W3 update, W5 new-topic links, W4 link new entries,
# W6 re-read for open references, W7 affected topics, W8 nominate, W9 judge, W10 propagate along links (<=3 hops),
# W11 link upkeep (cap). Question: Q1 parse, Q2 retrieve + link expansion, Q3 verify, Q4 action, Q5 compose.
# Same run_sample() contract as cup_mem.CupMemEngine, so repro/merge/run_ours.py and repro/sweep_distractors.py run it.
from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional

from cup_mem.retrieval.embedding import build_retriever

from . import prompts as P

CAP = 5          # stored links per place
HOPS = 3         # W10 propagation depth
Q_HOPS = 2       # Q2 link expansion depth
TOPK = 6         # Q2 entries per search phrase
LINK_PER = 3     # Q2 entries added per linked place
LINK_CAP = 10    # Q2 entries added through links in total


def _name(s: Any) -> str:
    s = re.sub(r"[^a-z0-9_/]+", "_", str(s or "").strip().lower()).strip("_/")
    return re.sub(r"_+", "_", s)


def _list(x) -> List[Dict[str, Any]]:
    return [v for v in (x or []) if isinstance(v, dict)] if isinstance(x, list) else []


class CM2Engine:
    def __init__(self, llm=None, embedding_model_path: Optional[str] = None, embedding_device: str = "cpu", **_):
        self.llm = llm
        self.embedding = build_retriever(embedding_model_path, device=embedding_device)
        self.reset()

    # ------------------------------------------------------------------ state
    def reset(self) -> None:
        self.topics: Dict[str, Dict[str, Any]] = {}   # name -> {description, note, subs: {sub: holds}}
        self.facts: Dict[str, Dict[str, Any]] = {}    # id -> entry
        self.links: Dict[str, List[Dict[str, str]]] = {}  # place -> [{to, reason, session}]
        self.open_refs: Dict[str, Dict[str, Any]] = {}  # id -> {fact_id, ref, reason, resolved}
        self._n = 0
        self.log: List[Dict[str, Any]] = []

    def _id(self, p: str) -> str:
        self._n += 1
        return f"{p}{self._n:04d}"

    def _call(self, phase: str, system: str, data: Any, sid: str = "", q: str = "") -> Dict[str, Any]:
        meta = {"phase": phase}
        if sid: meta["session_id"] = sid
        if q: meta["query_label"] = q
        try:
            out = self.llm.call_json(system, json.dumps(data, ensure_ascii=False, indent=1), extra_meta=meta)
        except Exception as ex:  # an unparsable reply is logged and treated as empty
            out = {"_error": repr(ex)[:300]}
        self.log.append({"phase": phase, "session": sid, "query": q, "out": out})
        return out if isinstance(out, dict) else {}

    def _call_text_in(self, phase: str, system: str, text: str, sid: str = "") -> Dict[str, Any]:
        # same as _call, but the user message is plain text (conversation turns read better as text than as a JSON list)
        try:
            out = self.llm.call_json(system, text, extra_meta={"phase": phase, "session_id": sid})
        except Exception as ex:
            out = {"_error": repr(ex)[:300]}
        self.log.append({"phase": phase, "session": sid, "out": out})
        return out if isinstance(out, dict) else {}

    def _remember_text(self) -> str:
        if not self.topics:
            return "What you already remember: nothing yet."
        lines = ["What you already remember:"]
        for t in self._topics_view(with_facts=3):
            lines.append(f"- {t['topic']}: {t['description']} (depends on: {t['depends_on']}); sub-topics: {', '.join(t['subtopics'])}")
            lines += [f"    - {x}" for x in t.get("some_entries", [])]
        return "\n".join(lines)

    def _current(self, topic: Optional[str] = None, sub: Optional[str] = None) -> List[Dict[str, Any]]:
        return [f for f in self.facts.values() if f["status"] != "stale"
                and (topic is None or f["topic"] == topic) and (sub is None or f["sub"] == sub)]

    def _show(self, f: Dict[str, Any], linked: str = "") -> Dict[str, Any]:
        st = {"current": "current", "possibly_changed": f"possibly changed ({f.get('status_reason', '')})",
              "stale": f"no longer true since {f.get('stale_time', '?')}: {f.get('status_reason', '')}"}[f["status"]]
        d = {"id": f["id"], "place": f"{f['topic']}/{f['sub']}", "kind": f["kind"], "status": st, "text": f["text"],
             "stated": f["time"]}
        if linked: d["linked"] = linked
        return d

    def _topics_view(self, with_facts: int = 3, exclude: Optional[set] = None) -> List[Dict[str, Any]]:
        out = []
        for name, t in self.topics.items():
            if exclude and name in exclude: continue
            out.append({"topic": name, "description": t["description"], "depends_on": t["note"],
                        "subtopics": sorted(t["subs"]),
                        **({"some_entries": [f["text"] for f in self._current(name)][-with_facts:]} if with_facts else {})})
        return out

    def _places_view(self, per: int = 3, with_entries: bool = True) -> List[Dict[str, Any]]:
        out = []
        for t, v in self.topics.items():
            for sname in v["subs"]:
                d = {"place": f"{t}/{sname}", "topic_about": v["description"], "depends_on": v["note"]}
                if with_entries: d["entries"] = [f["text"] for f in self._current(t, sname)][-per:]
                out.append(d)
        return out

    def _place_ok(self, k: str) -> str:
        k = _name(k)
        if not k: return ""
        t, _, s = k.partition("/")
        if t in self.topics:
            return f"{t}/{s}" if s and s in self.topics[t]["subs"] else t
        owners = [n for n, v in self.topics.items() if t in v["subs"]]
        return f"{owners[0]}/{t}" if len(owners) == 1 else ""

    # W11 (cap): adding a link beyond the cap asks which to keep.
    def _add_link(self, a: str, b: str, reason: str, sid: str) -> bool:
        a, b = self._place_ok(a), self._place_ok(b)
        if not a or not b or a == b or a.split("/")[0] == b and "/" in a or b.split("/")[0] == a and "/" in b or not reason:
            return False
        for x, y in ((a, b), (b, a)):
            lst = [n for n in self.links.get(x, []) if n["to"] != y] + [{"to": y, "reason": reason, "session": sid}]
            if len(lst) > CAP:
                keep = self._call("link_prune", P.PRUNE, {"place": x, "links": [{"place": n["to"], "reason": n["reason"]} for n in lst]}, sid).get("keep", [])
                kept = [n for n in lst if n["to"] in keep][:CAP]
                lst = kept if kept else lst[-CAP:]
            self.links[x] = lst
        return True

    # ------------------------------------------------------------------ write
    def write_session(self, sid: str, turns: List[str], when: str) -> Dict[str, Any]:
        rec: Dict[str, Any] = {"session_id": sid, "time": when}
        text = "\n\n".join(turns)
        # W1
        ex = self._call_text_in("w1_extract", P.EXTRACT, self._remember_text() + f"\n\nDate of the conversation: {when}\n\n"
                                + "\n\n".join(f"Turn {i + 1}: {x}" for i, x in enumerate(turns)), sid)
        got = [f for tu in _list(ex.get("turns")) for f in _list(tu.get("facts"))] + _list(ex.get("facts"))
        raw = [{"text": str(f.get("text", "")).strip(), "kind": str(f.get("kind", "state")).strip().lower(),
                "quote": str(f.get("quote", "")).strip()} for f in got]
        raw = [f for f in raw if f["text"]]
        rec["extracted"] = raw
        # W6 for references left open by earlier conversations
        found = self._reread(sid, turns, when, [r for r in self.open_refs.values() if not r["resolved"]])
        new_ids = self._store(sid, when, raw + found, rec)
        # W6 again for references the entries just stored left open (same conversation)
        fresh = [r for r in self.open_refs.values() if not r["resolved"] and r["fact_id"] in new_ids]
        if fresh:
            more = self._reread(sid, turns, when, fresh)
            if more:
                new_ids += self._store(sid, when, more, rec)
        # W7-W10
        self._invalidate(sid, when, new_ids, text, rec)
        return rec

    def _store(self, sid, when, raw, rec) -> List[str]:
        if not raw: return []
        cand = []
        for f in raw:
            fid = self._id("f")
            cand.append(dict(f, id=fid, kind=f["kind"] if f["kind"] in ("state", "rule", "record") else "state",
                             session=sid, time=when, status="current"))
        # W2
        pl = self._call("w2_place", P.PLACE, {"topics": self._topics_view(),
                                               "new_facts": [{"fact_id": f["id"], "text": f["text"], "kind": f["kind"]} for f in cand]}, sid)
        byid = {str(p.get("fact_id")): p for p in _list(pl.get("placements"))}
        new_topics = []
        for f in cand:
            p = byid.get(f["id"], {})
            t = _name(p.get("topic")) or "general"; s = _name(p.get("subtopic")).replace("/", "_") or "misc"
            if t not in self.topics:
                self.topics[t] = {"description": str(p.get("description", "")).strip(), "note": str(p.get("depends_on_note", "")).strip(), "subs": {}}
                new_topics.append(t)
            self.topics[t]["subs"].setdefault(s, "one" if str(p.get("holds", "")).lower() == "one" else "several")
            f["topic"], f["sub"] = t, s
        rec.setdefault("placements", []).extend({"id": f["id"], "place": f"{f['topic']}/{f['sub']}", "text": f["text"]} for f in cand)
        # W3, one call per sub-topic that already holds entries
        groups: Dict[tuple, List[Dict]] = {}
        for f in cand: groups.setdefault((f["topic"], f["sub"]), []).append(f)
        stored = []
        for (t, s), fs in groups.items():
            old = self._current(t, s)
            dec = {}
            if old:
                out = self._call("w3_update", P.UPDATE, {"holds": self.topics[t]["subs"][s],
                                                         "remembered": [self._show(o) for o in old],
                                                         "new_facts": [{"fact_id": f["id"], "text": f["text"], "kind": f["kind"]} for f in fs]}, sid)
                dec = {str(d.get("fact_id")): d for d in _list(out.get("decisions"))}
            for f in fs:
                d = dec.get(f["id"], {}); kind = str(d.get("decision", "ADD")).upper(); tgt = self.facts.get(str(d.get("target_fact_id", "")))
                rec.setdefault("updates", []).append({"id": f["id"], "decision": kind, "target": tgt["id"] if tgt else "", "reason": d.get("reason", "")})
                if kind == "SAME" and tgt:
                    if tgt["status"] == "possibly_changed": tgt["status"] = "current"
                    continue
                if kind in ("REPLACE", "REFINE") and tgt and tgt["status"] != "stale":
                    tgt.update(status="stale", stale_time=when, status_reason=f"{'replaced' if kind == 'REPLACE' else 'refined'} by: {f['text']}", replaced_by=f["id"])
                for o in self._current(t, s):  # a new entry settles a "possibly changed" mark in its sub-topic
                    if o["status"] == "possibly_changed" and kind != "ADD": o["status"] = "current"
                self.facts[f["id"]] = f; stored.append(f)
        # W5
        for t in new_topics:
            if len(self.topics) < 2: continue
            out = self._call("w5_new_topic", P.NEW_TOPIC, {"new_topic": {"topic": t, "description": self.topics[t]["description"], "depends_on": self.topics[t]["note"],
                                                                          "entries": [x["text"] for x in self._current(t)]},
                                                            "topics": self._topics_view(with_facts=2, exclude={t})}, sid)
            for l in _list(out.get("links"))[:CAP]:
                if self._add_link(t, l.get("other", ""), str(l.get("reason", "")).strip(), sid):
                    rec.setdefault("links_added", []).append({"from": t, "to": l.get("other"), "reason": l.get("reason"), "by": "w5"})
        # W4
        if stored:
            out = self._call("w4_link", P.LINK, {"new_facts": [{"fact_id": f["id"], "place": f"{f['topic']}/{f['sub']}", "text": f["text"], "kind": f["kind"]} for f in stored],
                                                 "places": self._places_view()}, sid)
            sids = {f["id"]: f for f in stored}
            for l in _list(out.get("links")):
                f = sids.get(str(l.get("fact_id"))); r = str(l.get("reason", "")).strip()
                if not f: continue
                if l.get("depends_on") and self._add_link(f"{f['topic']}/{f['sub']}", l["depends_on"], r, sid):
                    rec.setdefault("links_added", []).append({"from": f"{f['topic']}/{f['sub']}", "to": l["depends_on"], "reason": r, "by": "w4"})
                if str(l.get("depends_on_unseen", "")).strip():
                    rid = self._id("r")
                    self.open_refs[rid] = {"id": rid, "fact_id": f["id"], "ref": str(l["depends_on_unseen"]).strip(), "reason": r, "resolved": False, "session": sid}
                    rec.setdefault("open_refs_added", []).append(self.open_refs[rid])
        return [f["id"] for f in stored]

    # W6
    def _reread(self, sid, turns, when, refs) -> List[Dict[str, Any]]:
        if not refs: return []
        out = self._call("w6_reread", P.REREAD, {"open_references": [{"ref_id": r["id"], "reference": r["ref"], "needed_by": self.facts.get(r["fact_id"], {}).get("text", "")} for r in refs[:12]],
                                                  "date": when, "turns": turns}, sid)
        found = []
        for x in _list(out.get("results")):
            r = self.open_refs.get(str(x.get("ref_id")))
            if r and x.get("found") is True and str(x.get("text", "")).strip():
                r["resolved"] = True
                found.append({"text": str(x["text"]).strip(), "kind": str(x.get("kind", "state")).lower(), "quote": str(x.get("quote", "")).strip()})
        return found

    # W7-W10
    def _invalidate(self, sid, when, new_ids, text, rec) -> None:
        new = [self.facts[i] for i in new_ids if i in self.facts]
        if not new or len(self.facts) <= len(new): return
        direct = list(dict.fromkeys(f["topic"] for f in new))
        noted = {k: v for k, v in self.links.items() if k.split("/")[0] in direct}
        out = self._call("w7_affected", P.AFFECTED, {
            "memory": [{"topic": t, "depends_on": v["note"], "entries": ents} for t, v in self.topics.items()
                       if (ents := [x["text"] for x in self._current(t) if x["id"] not in new_ids])],
            "new_facts": [{"place": f"{f['topic']}/{f['sub']}", "text": f["text"]} for f in new],
            "links": {k: [{"to": n["to"], "reason": n["reason"]} for n in v] for k, v in noted.items()}}, sid)
        affected, why_t = [], {}
        for x in _list(out.get("topics")):
            if x.get("changed") is False or str(x.get("changed", "")).lower() == "false":
                continue
            t = _name(x.get("topic")).split("/")[0]
            if t in self.topics and t not in direct and t not in affected:
                affected.append(t); why_t[t] = {"relies_on": x.get("relies_on", ""), "why_checked": x.get("reason", "")}
        rec["affected_topics"] = affected
        trig = {"new_facts": [f["text"] for f in new], "words": [f["quote"] for f in new if f.get("quote")]}
        frontier = [(t, dict(trig, **why_t.get(t, {})), None) for t in direct + affected[:6]]
        seen_t = set()
        for hop in range(HOPS + 1):
            nxt = []
            for t, tg, src in frontier:
                key = (t, json.dumps(tg)[:200])
                if key in seen_t: continue
                seen_t.add(key)
                cands = [x for x in self._current(t) if x["id"] not in new_ids and x["session"] != sid]
                if not cands: continue
                nom = self._call("w8_nominate", P.NOMINATE, {"remembered": [self._show(x) for x in cands], "trigger": tg}, sid)
                for c in _list(nom.get("candidates"))[:3]:
                    f = self.facts.get(str(c.get("fact_id")))
                    if not f or f["status"] == "stale" or f["id"] in new_ids: continue
                    j = self._call("w9_judge", P.JUDGE, {"remembered": self._show(f), "new": tg, "why_suspected": c.get("reason", "")}, sid)
                    v = str(j.get("verdict", "")).upper(); why = str(j.get("reason", "")).strip()
                    rec.setdefault("judged", []).append({"id": f["id"], "text": f["text"], "verdict": v, "reason": why, "hop": hop})
                    if v not in ("CHANGED", "UNCLEAR"): continue
                    if v == "CHANGED":
                        f.update(status="stale", stale_time=when, status_reason=why)
                    else:
                        f.update(status="possibly_changed", status_reason=why)
                    # a confirmed effect across topics becomes a stored link (W11 keeps the cap)
                    for nf in new:
                        if nf["topic"] != f["topic"] or nf["sub"] != f["sub"]:
                            if self._add_link(f"{nf['topic']}/{nf['sub']}", f"{f['topic']}/{f['sub']}", why, sid):
                                rec.setdefault("links_added", []).append({"from": f"{nf['topic']}/{nf['sub']}", "to": f"{f['topic']}/{f['sub']}", "reason": why, "by": "w9"})
                                break
                    # W10: what depends on the changed entry
                    if hop < HOPS:
                        tg2 = {"no_longer_true" if v == "CHANGED" else "possibly_changed": f["text"], "because": why, "new_facts": trig["new_facts"]}
                        for place in [f"{f['topic']}/{f['sub']}", f["topic"]]:
                            for n in self.links.get(place, []):
                                nxt.append((n["to"].split("/")[0], dict(tg2, why_checked=f"linked to {place}: {n['reason']}"), place))
            frontier = nxt
            if not frontier: break

    # ------------------------------------------------------------------ question
    def answer_query(self, label: str, question: str) -> Dict[str, Any]:
        qlog: Dict[str, Any] = {}
        pq = self._call("q1_parse", P.PARSE, {"question": question}, q=label)
        qlog["parse"] = pq
        phrases = [question] + [str(x) for x in (pq.get("look_up") or []) if str(x).strip()][:8]
        for k in ("assumes", "given"):
            if pq.get(k): phrases.append(str(pq[k]))
        allf = list(self.facts.values())
        hits: Dict[str, str] = {}
        for ph in phrases:
            for e in self.embedding.rank(query_text=ph, candidates=allf, text_getter=lambda f: f"{f['topic']} {f['sub']}: {f['text']}", top_k=TOPK):
                hits.setdefault(e["item"]["id"], "")
        # whole sub-topic of every hit, so the history of a value is seen together
        for fid in list(hits):
            f = self.facts[fid]
            for o in [x for x in allf if x["topic"] == f["topic"] and x["sub"] == f["sub"]][-6:]:
                hits.setdefault(o["id"], "")
        # link expansion
        places = list(dict.fromkeys(p for fid in hits for p in (f"{self.facts[fid]['topic']}/{self.facts[fid]['sub']}", self.facts[fid]["topic"])))
        hit_subs = {f"{self.facts[fid]['topic']}/{self.facts[fid]['sub']}" for fid in hits}
        seen, frontier, added = set(hit_subs), list(places), 0  # a linked sub-topic of an already-hit topic still counts
        for _ in range(Q_HOPS):
            nxt = []
            for p in frontier:
                for n in self.links.get(p, []):
                    to = n["to"]
                    if to in seen: continue
                    seen.add(to); nxt.append(to)
                    t, _, s = to.partition("/")
                    pool = [x for x in self._current(t, s or None) if x["id"] not in hits]
                    for e in self.embedding.rank(query_text=question, candidates=pool, text_getter=lambda f: f["text"], top_k=LINK_PER):
                        if added >= LINK_CAP: break
                        hits[e["item"]["id"]] = f"from {p}: {n['reason']}"; added += 1
            frontier = nxt
        # Q2b: ask for what is missing (next step of a chain, deciding rule, ...), by place or phrase; up to 2 rounds
        qlog["lookup_more"] = []
        for _ in range(2):
            mem = [self._show(self.facts[i], hits[i]) for i in sorted(hits, key=lambda i: (self.facts[i]["time"], i))]
            more = self._call("q2b_lookup_more", P.LOOKUP_MORE, {"question": question, "memory": mem,
                                                                 "places": self._places_view(with_entries=False)}, q=label)
            qlog["lookup_more"].append(more)
            before = len(hits)
            for pl in [str(x) for x in (more.get("places") or [])][:6]:
                k = self._place_ok(pl)
                if not k: continue
                t, _, sb = k.partition("/")
                for f in [x for x in allf if x["topic"] == t and (not sb or x["sub"] == sb)][-8:]:
                    hits.setdefault(f["id"], f"asked for: {k}")
            for ph in [str(x) for x in (more.get("look_up") or []) if str(x).strip()][:6]:
                for e in self.embedding.rank(query_text=ph, candidates=allf, text_getter=lambda f: f"{f['topic']} {f['sub']}: {f['text']}", top_k=4):
                    hits.setdefault(e["item"]["id"], "")
            if len(hits) == before: break
        mem = [self._show(self.facts[i], hits[i]) for i in sorted(hits, key=lambda i: (self.facts[i]["time"], i))]
        qlog["retrieved"] = mem
        ver = self._call("q3_verify", P.VERIFY, {"memory": mem, "question": question, "given": pq.get("given", ""), "assumes": pq.get("assumes", "")}, q=label)
        st = str(ver.get("verdict", "UNRESOLVED")).upper()
        qlog["verdict"] = dict(ver, status=st if st in ("SUPPORTED", "OUTDATED", "UNRESOLVED") else "UNRESOLVED")
        act = self._call("q4_action", P.ACTION, {"verdict": ver, "task": pq.get("task", "answer"), "question": question}, q=label)
        qlog["action"] = act
        msgs = [{"role": "system", "content": P.COMPOSE},
                {"role": "user", "content": json.dumps({"question": question, "decision": act, "verdict": {k: ver.get(k) for k in ("verdict", "true_now", "applies_now", "reason", "steps")},
                                                        "memory": [m for m in mem if not m["status"].startswith("no longer")] + [m for m in mem if m["status"].startswith("no longer")]},
                                                       ensure_ascii=False, indent=1)}]
        ans = self.llm.call_text(msgs, extra_meta={"phase": "q5_compose", "query_label": label},
                                 extra_request_kwargs={"response_format": {"type": "text"}})  # the reply is prose, not JSON
        qlog["answer"] = {"answer": (ans or "").strip()}
        return qlog

    # ------------------------------------------------------------------ harness contract
    def run_sample(self, item: Dict[str, Any], *, sample_index: int = 0, session_mode: str = "full", progress_callback=None) -> Dict[str, Any]:
        self.reset()
        if hasattr(self.llm, "reset_usage_tracking"): self.llm.reset_usage_tracking()
        sessions = item.get("haystack_session", []); stamps = item.get("timestamps", [])
        logs, qlogs, t0 = [], {}, time.time()
        # Opt-in honest-score probe (CUPMEM_LOOP=pre_probe, added 2026-12-06; off by default, so the frozen runs are
        # unchanged): ask the three probing queries against memory just before the new-fact session, read-only, with
        # the LLM client in peek mode (fresh outputs are not cached). Same protocol as CUP-Mem's and the plain LLM's.
        import os as _os
        rsi = item.get("relevant_session_index") or []
        new_idx = int(rsi[1]) if "pre_probe" in _os.environ.get("CUPMEM_LOOP", "").split(",") and len(rsi) > 1 else -1
        pre: Dict[str, Any] = {}
        for i, sess in enumerate(sessions):
            if i == new_idx:
                peek = getattr(self.llm, "peek", None)
                if peek is not None: self.llm.peek = True
                try:
                    for label, q in (item.get("probing_queries") or {}).items():
                        pl = self.answer_query(label, str(q))
                        pre[label] = {"verdict": pl.get("verdict", {}).get("status", ""), "answer": pl.get("answer", {}).get("answer", "")}
                finally:
                    if peek is not None: self.llm.peek = peek
            turns = [str(m.get("content", "")).strip() for m in sess if isinstance(m, dict) and m.get("role") == "user" and str(m.get("content", "")).strip()]
            sid = f"s_{i:03d}"
            r = self.write_session(sid, turns, stamps[i] if i < len(stamps) else "")
            r["user_turns"] = [{"content": t} for t in turns]
            r["session_index"] = i
            r["session_summary"] = {"delta_count": len(r.get("updates", [])), "accepted_delta_count": len(r.get("updates", []))}
            logs.append(r)
            if progress_callback: progress_callback({"phase": "session_complete", "completed_sessions": i + 1})
        for label, q in (item.get("probing_queries") or {}).items():
            if progress_callback: progress_callback({"phase": "query_start", "query_label": label})
            qlogs[label] = self.answer_query(label, str(q))
        return {"uid": item.get("uid"), "system": "cm2", "session_logs": logs, "query_logs": qlogs,
                "chunk_bank": [{"text": f["text"]} for f in self.facts.values()],
                "final_profile_snapshot": {
                    "active_profile": {f"{t}/{s}": [dict(value=f["text"], status="ACTIVE" if f["status"] == "current" else f["status"].upper(), **{k: f[k] for k in ("id", "kind", "time")})
                                                    for f in self._current(t, s)] for t, v in self.topics.items() for s in v["subs"]},
                    "stale_archive": [dict(value=f["text"], **{k: f.get(k) for k in ("id", "kind", "time", "stale_time", "status_reason")}) for f in self.facts.values() if f["status"] == "stale"],
                    "unknown_current": []},
                "pre_invalidation_probes": pre,
                "topics": self.topics, "links": self.links, "open_refs": list(self.open_refs.values()),
                "llm_log": self.log, "elapsed_s": round(time.time() - t0, 1)}
