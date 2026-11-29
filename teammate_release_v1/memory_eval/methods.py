"""Current native CUPMem composition adapter only."""
from dataclasses import asdict
from .data import assert_query_knowledge

class NativeCupMem:
    name = "cupmem"

    def __init__(self, engine):
        self.engine = engine
        self.sessions, self.naive_timezone = [], None

    def reset(self):
        self.engine.reset()
        self.sessions = []

    def ingest(self, session):
        if self.sessions and session.index <= self.sessions[-1].index:
            raise ValueError("Sessions must be ingested once in original order")
        result = self.engine.process_session(session=list(session.messages), session_index=session.index,
                                            session_time=session.timestamp or "")
        self.sessions.append(session)
        return result

    def answer(self, probe):
        assert_query_knowledge(probe, self.sessions, self.naive_timezone)
        submitted_query = probe.model_query()
        return {"probe": asdict(probe), "submitted_query": submitted_query,
                "query_protocol_version": probe.query_protocol_version,
                "public_context_additions": probe.context_additions(),
                "native_result": self.engine.answer_query(query_label=probe.label, query_text=submitted_query)}

    def snapshot(self):
        native = self.engine.store.to_snapshot()
        deltas = {d.delta_id: d.to_dict() for d in self.engine.delta_store}
        chunks = {c.chunk_id: c.to_dict() for c in self.engine.chunk_bank}
        views = []
        items = [(item, "current") for group in native.get("active_profile", {}).values() for item in group]
        items += [(item, "stale") for item in native.get("stale_archive", [])]
        items += [(item, "unknown") for item in native.get("unknown_current", [])]
        for item, status in items:
            src = [deltas[i] for i in item.get("source_delta_ids", []) if i in deltas]
            types = {d.get("source_type") for d in src}
            complete = bool(src) and len(src) == len(item.get("source_delta_ids", []))
            kind = ("observation" if types == {"explicit"} else "belief" if types == {"inferred"} else None) if complete else None
            sources = []
            for d in src:
                for cid in d.get("evidence_chunk_ids", []):
                    c = chunks.get(cid, {})
                    for turn in c.get("source_turn_ids", []):
                        sources.append({"session_id": d.get("session_id"), "session_index": d.get("session_index"),
                            "turn_id": turn, "observation_timestamp": d.get("session_time") or None})
            times = {s["observation_timestamp"] for s in sources}
            views.append({"id": item.get("item_id"), "text": item.get("value"), "kind": kind,
                "status": status, "native_status": item.get("status"), "sources": sources,
                "observation_timestamp": next(iter(times)) if len(times) == 1 else None,
                "fact_key": None, "scope": {"bucket": item.get("bucket"), "local_track": item.get("local_track")},
                "effective_time": None, "valid_from": None, "valid_to": None,
                "supporting_evidence_ids": item.get("evidence_chunk_ids", []),
                "parent_dependencies": None, "supporting_rule_ids": None,
                "classification_basis": "native source_type; null means absent or mixed",
                "native_source_delta_ids": item.get("source_delta_ids", [])})
        return {"native": native, "diagnostic_view": views}
