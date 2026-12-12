from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from ..memory.models import BucketTrackRef, SessionChunk, maybe_dict_list
from ..memory.schema import _schemas, current_dynamic_schema, is_valid_bucket, is_valid_bucket_track, parent_bucket_for_track
from ..prompt_lib.templates import SCHEMA_EXPANDER_PROMPT


_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,47}$")

SCHEMA_EXPANDER_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "chunk_id": {"type": "string"},
                    "proposition": {"type": "string"},
                    "best_existing_bucket": {"type": "string"},
                    "best_existing_track": {"type": "string"},
                    "is_durable_state": {"type": "boolean"},
                    "is_one_off_event_purchase_or_plan": {"type": "boolean"},
                    "fit": {"type": "string", "enum": ["exact", "acceptable", "poor"]},
                    "fit_reasoning": {"type": "string"},
                    "action": {"type": "string", "enum": ["use_existing", "new_track", "new_bucket"]},
                    "why_existing_insufficient": {"type": "string"},
                    "new_bucket": {"type": "string"},
                    "new_bucket_description": {"type": "string"},
                    "new_track": {"type": "string"},
                    "new_track_description": {"type": "string"},
                    "new_track_cardinality": {"type": "string", "enum": ["single", "multi", ""]},
                },
                "required": [
                    "chunk_id", "proposition", "best_existing_bucket", "best_existing_track", "is_durable_state",
                    "is_one_off_event_purchase_or_plan", "fit", "fit_reasoning",
                    "action", "why_existing_insufficient", "new_bucket", "new_bucket_description", "new_track", "new_track_description",
                    "new_track_cardinality",
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["decisions"],
    "additionalProperties": False,
}


def _normalize_name(value: Any) -> str:
    name = re.sub(r"[\s\-/]+", "_", str(value or "").strip().lower())
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9_]", "", name)).strip("_")


def _track_text(track_name: str, description: str) -> str:
    return f"{track_name.replace('_', ' ')}: {description}"


class SchemaExpanderMixin:
    """Opt-in (CUPMEM_DYNAMIC_SCHEMA=1) taxonomy step: lets the model add buckets/tracks before delta extraction."""

    def _track_occupancy(self, store_view) -> List[Dict[str, Any]]:
        occupancy: List[Dict[str, Any]] = []
        for (bucket, local_track), items in store_view.active_items.items():
            if items:
                occupancy.append(
                    {
                        "track": f"{bucket}/{local_track}",
                        "active_item_count": len(items),
                        "examples": [self._preview_text(item.value) for item in items[-2:]],
                    }
                )
        return occupancy

    def _build_schema_expander_payload(self, *, session_id: str, valid_chunks: List[SessionChunk], store_view) -> str:
        return json.dumps(
            {
                "session_id": session_id,
                "bucket_track_schema": self.schema_text,
                "track_occupancy": self._track_occupancy(store_view),
                "valid_chunks": [
                    {
                        "chunk_id": chunk.chunk_id,
                        "text": chunk.text,
                        "chunk_type": chunk.chunk_type,
                        "temporal_scope": chunk.temporal_scope,
                        "candidate_bucket_tracks": [ref.to_dict() for ref in chunk.candidate_bucket_tracks],
                    }
                    for chunk in valid_chunks
                ],
            },
            ensure_ascii=False,
            indent=2,
        )

    def _near_duplicate_track(self, track: str, description: str) -> str:
        """MiniLM cosine of a proposed track against every existing track. Calibrated on hand-made cases: renames of
        predefined tracks score >= 0.55 and new kinds of state <= 0.45. Learned tracks are narrow, so a lower bar."""
        embedding = getattr(self, "embedding", None)
        candidates = [(b, t, ts) for b, bs in _schemas().items() for t, ts in bs.tracks.items()]
        if embedding is None or not candidates:
            return ""
        ranked = embedding.rank(
            query_text=_track_text(track, description),
            candidates=candidates,
            text_getter=lambda c: _track_text(c[1], c[2].description),
            top_k=len(candidates),
        )
        for hit in ranked:
            bucket, name, schema = hit["item"]
            bar = float(os.environ.get("CUPMEM_DYN_DUP_SIM_LEARNED" if schema.learned_in else "CUPMEM_DYN_DUP_SIM",
                                       "0.45" if schema.learned_in else "0.50"))
            if hit["score"] >= bar:
                return f"{bucket}/{name}:{hit['score']:.2f}"
        return ""

    def _apply_schema_decision(
        self,
        raw: Dict[str, Any],
        *,
        session_id: str,
        new_buckets_this_session: List[str],
        chunk: Optional[SessionChunk] = None,
        added_this_session: int = 0,
    ) -> Tuple[Optional[Tuple[str, str]], str]:
        """Validate one decision and register any new category. Returns (placement for a NEW category, outcome)."""
        registry = current_dynamic_schema()
        action = str(raw.get("action", "use_existing")).strip()
        if registry is None or action == "use_existing":
            return None, "use_existing"
        # Hard gates mirroring the prompt's criteria, enforced on the model's own structured answers.
        if raw.get("fit") != "poor":
            return None, "rejected:gate:fit_not_poor"
        if raw.get("is_durable_state") is not True or raw.get("is_one_off_event_purchase_or_plan") is not False:
            return None, "rejected:gate:not_durable_or_one_off"
        if chunk is not None and chunk.chunk_type != "explicit_state":
            return None, f"rejected:gate:chunk_type:{chunk.chunk_type}"
        bucket = _normalize_name(raw.get("new_bucket"))
        track = _normalize_name(raw.get("new_track"))
        description = " ".join(str(raw.get("new_track_description", "")).split())
        cardinality = str(raw.get("new_track_cardinality", "")).strip() or "multi"
        if cardinality not in {"single", "multi"}:
            cardinality = "multi"
        if not _NAME_RE.match(bucket or "") or not _NAME_RE.match(track or ""):
            return None, "rejected:invalid_name"
        if not description:
            return None, "rejected:missing_track_description"
        if not is_valid_bucket_track(bucket, track) and added_this_session >= int(os.environ.get("CUPMEM_DYN_MAX_PER_SESSION", "1")):
            return None, "rejected:session_category_cap"
        if is_valid_bucket_track(bucket, track):
            if not registry.buckets[bucket].tracks[track].learned_in:
                return None, "rejected:already_predefined"
            # Same learned name proposed again (e.g. by an earlier chunk of this session): reuse it, add nothing.
            return (bucket, track), "reused_learned_name"
        other_parent = parent_bucket_for_track(track)
        if other_parent and other_parent != bucket:
            return None, f"rejected:track_name_exists_in:{other_parent}"
        duplicate_of = self._near_duplicate_track(track, description)
        if duplicate_of:
            return None, f"rejected:near_duplicate_of:{duplicate_of}"
        learned = registry.learned_tracks()
        if len(learned) >= int(os.environ.get("CUPMEM_DYN_MAX_TRACKS", "6")):
            return None, "rejected:sample_track_cap"
        if not is_valid_bucket(bucket):
            bucket_description = " ".join(str(raw.get("new_bucket_description", "")).split())
            learned_buckets = [name for name, schema in registry.buckets.items() if schema.learned_in]
            if action != "new_bucket" and not bucket_description:
                return None, "rejected:unknown_parent_bucket"
            if not bucket_description:
                return None, "rejected:missing_bucket_description"
            if new_buckets_this_session:
                return None, "rejected:session_bucket_cap"
            if len(learned_buckets) >= int(os.environ.get("CUPMEM_DYN_MAX_BUCKETS", "4")):
                return None, "rejected:sample_bucket_cap"
            registry.add_bucket(bucket, bucket_description, session_id)
            new_buckets_this_session.append(bucket)
            outcome = "added_bucket_and_track"
        else:
            outcome = "added_track"
        registry.add_track(bucket, track, cardinality, description, session_id)
        return (bucket, track), outcome

    def expand_schema(self, *, session_id: str, valid_chunks: List[SessionChunk], store_view) -> Dict[str, Any]:
        if not valid_chunks or current_dynamic_schema() is None or not getattr(self, "dynamic_schema", False):
            return {"raw_payload": {}, "decision_logs": [], "added": []}
        if getattr(self, "empty_schema", False):
            return self.build_schema(session_id=session_id, valid_chunks=valid_chunks, store_view=store_view)
        # Low temperature as for the latent-invalidation proposer: taxonomy changes should not hinge on sampling noise.
        extra_request_kwargs: Dict[str, Any] = {"temperature": float(os.environ.get("CUPMEM_SCHEMA_TEMPERATURE", "0.3"))}
        if os.environ.get("CUPMEM_SCHEMA_THINKING", "") == "1":
            extra_request_kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": True}}
        payload = self.llm.call_json_with_schema(
            SCHEMA_EXPANDER_PROMPT,
            self._build_schema_expander_payload(session_id=session_id, valid_chunks=valid_chunks, store_view=store_view),
            json_schema=SCHEMA_EXPANDER_JSON_SCHEMA,
            schema_name="schema_expansion",
            extra_meta={"phase": "schema_expander", "session_id": session_id},
            extra_request_kwargs=extra_request_kwargs,
        )
        chunk_map = {chunk.chunk_id: chunk for chunk in valid_chunks}
        added_before = len(current_dynamic_schema().added)
        new_buckets_this_session: List[str] = []
        decision_logs: List[Dict[str, Any]] = []
        for raw in maybe_dict_list(payload.get("decisions", [])):
            chunk = chunk_map.get(str(raw.get("chunk_id", "")).strip())
            placement, outcome = self._apply_schema_decision(
                raw,
                session_id=session_id,
                new_buckets_this_session=new_buckets_this_session,
                chunk=chunk,
                added_this_session=len(current_dynamic_schema().added) - added_before,
            )
            if placement is not None and chunk is not None:
                # Only new-category placements touch the chunk; `use_existing` leaves the write path unchanged.
                ref = BucketTrackRef(bucket=placement[0], local_track=placement[1])
                chunk.candidate_bucket_tracks = [ref] + [
                    r for r in chunk.candidate_bucket_tracks if (r.bucket, r.local_track) != placement
                ][:2]
            decision_logs.append({**raw, "outcome": outcome, "chunk_found": chunk is not None})
        return {
            "raw_payload": payload,
            "decision_logs": decision_logs,
            "added": current_dynamic_schema().added[added_before:],
        }
