from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from ..loop_flags import on as loop_on
from ..memory.models import SessionDelta
from ..memory.schema import current_dynamic_schema, is_valid_bucket_track
from ..prompt_lib.templates import MEMORY_ARRANGER_PROMPT, MEMORY_CONSEQUENCE_EDITOR_PROMPT, MEMORY_EDITOR_PROMPT

_SLUG = re.compile(r"[^a-z0-9_]+")


def _slug(text: str) -> str:
    return _SLUG.sub("_", str(text).strip().lower()).strip("_")[:48]


class MemoryEditorMixin:
    """Loop flag mem_edit: after a session is committed, the LLM sees the whole memory plus the session's user turns
    and edits memory directly (ADD / REVISE / DOUBT / ARCHIVE / RESTORE). Archiving needs quoted evidence."""

    def edit_memory(self, *, session_id: str, session_index: int, session_time: str, user_turns: List[Dict[str, str]]) -> Dict[str, Any]:
        store = self.store
        active = [item for items in store.active_items.values() for item in items]
        written = [item for item in active if item.created_session_index == session_index]
        older = [item for item in active if item.created_session_index != session_index]
        stale = sorted(store.stale_archive, key=lambda item: item.last_updated)[-8:]

        def brief(item, **extra):
            return {"item_id": item.item_id, "session": item.created_session_index, "topic": f"{item.bucket}/{item.local_track}",
                    "fact": item.value, **extra}

        memory = [brief(item, status="DOUBTED" if item.active_strength == "WEAK" else "ACTIVE") for item in sorted(older, key=lambda i: i.created_session_index)]
        memory += [brief(item, status="ARCHIVED") for item in stale]
        topics = sorted({f"{b}/{t}" for (b, t), items in store.active_items.items()} | {f"{i.bucket}/{i.local_track}" for i in store.stale_archive})
        consequence = loop_on("mem_edit2")  # v2: consequence check + at most 3 missed facts, no REVISE
        if consequence:
            body = {"session_id": session_id, "session_time": session_time, "session_user_turns": user_turns,
                    "written_this_session": [brief(item) for item in written],
                    "older_memory": [m for m in memory if m["status"] != "ARCHIVED"],
                    "archived_this_session": [brief(item, pipeline_reason=getattr(store, "archive_notes", {}).get(item.item_id, ""))
                                              for item in store.stale_archive if item.last_updated == session_time],
                    "recently_archived": [m for m in memory if m["status"] == "ARCHIVED"], "topics": topics}
        else:
            body = {"session_id": session_id, "session_time": session_time, "session_user_turns": user_turns,
                    "written_this_session": [brief(item) for item in written], "memory": memory, "topics": topics}
        payload = self._llm_call_json(
            phase="memory_editor",
            system_prompt=MEMORY_CONSEQUENCE_EDITOR_PROMPT if consequence else MEMORY_EDITOR_PROMPT,
            user_payload=json.dumps(body, ensure_ascii=False, indent=2),
            session_id=session_id,
            # loop flag edit_think: this one call reasons before answering (Qwen thinking-mode sampling)
            extra_request_kwargs={"temperature": 0.6, "top_p": 0.95,
                                  "extra_body": {"top_k": 20, "chat_template_kwargs": {"enable_thinking": True}}} if loop_on("edit_think") else None,
        )
        edits = payload.get("edits", []) if isinstance(payload, dict) else []
        logs: List[Dict[str, Any]] = []
        protected = {item.item_id for item in written}
        for n, edit in enumerate(edits if isinstance(edits, list) else []):
            if not isinstance(edit, dict):
                continue
            op = str(edit.get("op", "")).strip().upper()
            item_id = str(edit.get("item_id", "")).strip()
            reason = str(edit.get("reason", "")).strip()
            fact = str(edit.get("fact", "")).strip()
            result = "skipped"
            if consequence and op == "REVISE":
                op = ""
            if op == "ADD" and consequence and sum(1 for log in logs if log["result"].startswith("added")) >= 3:
                op = ""
            if op == "ADD" and fact:
                bucket, _, track = str(edit.get("topic", "")).strip().partition("/")
                bucket, track = _slug(bucket) or "general", _slug(track) or "facts"
                if not is_valid_bucket_track(bucket, track):
                    registry = current_dynamic_schema()
                    if registry is not None:
                        if bucket not in registry.buckets:
                            registry.add_bucket(bucket, bucket.replace("_", " "), session_id)
                        registry.add_track(bucket, track, "multi", track.replace("_", " "), session_id)
                if is_valid_bucket_track(bucket, track):
                    delta = SessionDelta(delta_id=f"me_{session_index:03d}_{n}", session_id=session_id, session_index=session_index,
                                         session_time=session_time, bucket=bucket, local_track=track, proposed_value=fact,
                                         source_type="memory_editor", evidence_chunk_ids=[], confidence=0.8)
                    item = store._make_active_item(delta, timestamp=session_time)
                    store.active_items[(bucket, track)].append(item)
                    protected.add(item.item_id)
                    result = f"added {item.item_id}"
                else:
                    result = "invalid topic"
            elif op in {"REVISE", "DOUBT", "ARCHIVE"}:
                target = store._find_active_item(item_id) if item_id else None
                if target is None:
                    result = "unknown item"
                elif op == "REVISE" and fact:
                    target.revision_history.append({"event": "revised", "old_value": target.value, "session_index": session_index, "timestamp": session_time})
                    target.value, target.last_updated = fact, session_time
                    result = "revised"
                elif item_id in protected:
                    result = "protected: written this session"
                elif op in {"ARCHIVE", "DOUBT"} and consequence and len(str(edit.get("conflict", "")).split()) < 5:
                    result = "no conflict stated"
                elif op in {"ARCHIVE", "DOUBT"} and consequence and sum(1 for log in logs if log["result"] == op.lower() + "d") >= 2:
                    result = f"{op.lower()} cap (2 per session)"
                elif op == "DOUBT" and consequence and not self._quoted(str(edit.get("evidence", "")), user_turns):
                    result = "evidence not found in the user's turns"
                elif op == "DOUBT":
                    target.active_strength, target.last_updated = "WEAK", session_time
                    target.revision_history.append({"event": "weak_challenge", "reason": reason, "source_proposal_id": f"me_{session_index:03d}_{n}",
                                                    "source_delta_ids": [], "source_session_id": session_id,
                                                    "source_session_index": session_index, "timestamp": session_time})
                    result = "doubted"
                elif op in {"ARCHIVE", "DOUBT"} and consequence and not self._quoted(str(edit.get("evidence", "")), user_turns):
                    result = "evidence not found in the user's turns"
                elif op == "ARCHIVE" and consequence and sum(1 for log in logs if log["result"] == "archived") >= 3:
                    result = "archive cap (3 per session)"
                elif op == "ARCHIVE" and str(edit.get("evidence", "")).strip():
                    store._remove_active_item(target.item_id)
                    store._archive_active_item(target, reason="MEMORY_EDITOR_ARCHIVE", delta_id=f"me_{session_index:03d}_{n}",
                                               timestamp=session_time, reason_text=f"{reason} (user said: {str(edit.get('evidence', '')).strip()})")
                    result = "archived"
                else:
                    result = "archive without evidence"
            elif op == "RESTORE" and consequence and sum(1 for log in logs if log["result"] == "restored") >= 2:
                result = "restore cap (2 per session)"
            elif op == "RESTORE" and item_id:
                target = next((item for item in store.stale_archive if item.item_id == item_id), None)
                if target is None:
                    result = "unknown archived item"
                else:
                    store.stale_archive.remove(target)
                    target.status, target.last_updated = "ACTIVE", session_time
                    target.revision_history.append({"event": "restored", "reason": reason, "session_index": session_index, "timestamp": session_time})
                    store.active_items[(target.bucket, target.local_track)].append(target)
                    result = "restored"
            logs.append({"edit": edit, "result": result})
        return {"raw_payload": payload, "edit_logs": logs}

    @staticmethod
    def _quoted(evidence: str, user_turns: List[Dict[str, str]]) -> bool:
        """The evidence must be the user's own words: at least 60% of its words appear in this session's user turns."""
        words = re.findall(r"[a-z0-9']+", evidence.lower())
        if len(words) < 3:
            return False
        said = set(re.findall(r"[a-z0-9']+", " ".join(turn.get("content", "") for turn in user_turns).lower()))
        return sum(word in said for word in words) / len(words) >= 0.6

    def arrange_memory(self, *, session_id: str) -> Dict[str, Any]:
        """Loop flag mem_arrange: after a session, the LLM groups every stored fact into subjects, orders each subject in
        time and marks the current facts. Nothing is archived or rewritten. The arrangement is kept beside the snapshot
        (store.__dict__["arrangement"]), so the other write prompts stay byte-identical."""
        store = self.store
        items = [item for items in store.active_items.values() for item in items] + list(store.stale_archive)
        items.sort(key=lambda item: (item.created_session_index, item.item_id))
        facts = [{"item_id": item.item_id, "session": item.created_session_index,
                  "status": "ARCHIVED" if item.status == "STALE" else ("DOUBTED" if item.active_strength == "WEAK" else "ACTIVE"),
                  "fact": item.value} for item in items]
        previous = store.__dict__.get("arrangement", [])
        payload = self._llm_call_json(
            phase="memory_arranger",
            system_prompt=MEMORY_ARRANGER_PROMPT,
            user_payload=json.dumps({"facts": facts, "previous_subjects": previous}, ensure_ascii=False, indent=2),
            session_id=session_id,
        )
        known = {item.item_id for item in items}
        subjects, placed = [], set()
        for subject in (payload.get("subjects") or []) if isinstance(payload, dict) else []:
            if not isinstance(subject, dict):
                continue
            ids = [i for i in (subject.get("item_ids") or []) if i in known and i not in placed]
            if not ids:
                continue
            placed.update(ids)
            subjects.append({"subject": str(subject.get("subject", "")).strip() or "other",
                             "item_ids": ids,
                             "current_ids": [i for i in (subject.get("current_ids") or []) if i in ids],
                             "change": str(subject.get("change", "")).strip()})
        for item in items:  # anything the arranger left out keeps a subject of its own
            if item.item_id not in placed:
                subjects.append({"subject": f"{item.bucket}/{item.local_track}", "item_ids": [item.item_id],
                                 "current_ids": [item.item_id] if item.status != "STALE" else [], "change": ""})
        store.__dict__["arrangement"] = subjects
        return {"raw_payload": payload, "subject_count": len(subjects)}

    def soften_invalidation(self, decision) -> None:
        """Loop flag soft_inval: a latent-lane invalidation only casts doubt; archiving is left to direct evidence."""
        if loop_on("soft_inval") and decision.decision in {"INDIRECT_INVALIDATE", "SET_UNKNOWN_CURRENT"}:
            decision.decision = "WEAK_CHALLENGE" if decision.target_item_id else "NO_OP"
