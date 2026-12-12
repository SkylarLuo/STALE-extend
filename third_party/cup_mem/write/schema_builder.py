from __future__ import annotations

import difflib
import json
import os
from typing import Any, Dict, List, Optional, Tuple

from ..memory.models import BucketTrackRef, SessionChunk, maybe_dict_list
from ..memory.schema import _schemas, current_dynamic_schema, is_valid_bucket, is_valid_bucket_track, parent_bucket_for_track
from ..prompt_lib.templates import SCHEMA_BUILDER_PROMPT, SCHEMA_CONSOLIDATOR_PROMPT, STATE_PROPOSER_PROMPT
from .schema_expander import SchemaExpanderMixin, _NAME_RE, _normalize_name, _track_text


SCHEMA_BUILDER_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "chunk_id": {"type": "string"},
                    "proposition": {"type": "string"},
                    "state_kind": {"type": "string"},
                    "updates_existing": {"type": "boolean"},
                    "related_track": {"type": "string"},
                    "placement": {"type": "string", "enum": ["existing", "new_track", "new_bucket"]},
                    "bucket": {"type": "string"},
                    "track": {"type": "string"},
                    "bucket_description": {"type": "string"},
                    "track_description": {"type": "string"},
                    "cardinality": {"type": "string", "enum": ["single", "multi", ""]},
                },
                "required": [
                    "chunk_id", "proposition", "state_kind", "updates_existing", "related_track", "placement",
                    "bucket", "track", "bucket_description", "track_description", "cardinality",
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["decisions"],
    "additionalProperties": False,
}


STATE_PROPOSER_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "chunk_id": {"type": "string"},
                    "proposition": {"type": "string"},
                    "subject": {"type": "string"},
                    "state_kind": {"type": "string"},
                    "proposed_bucket": {"type": "string"},
                    "proposed_track": {"type": "string"},
                    "track_description": {"type": "string"},
                },
                "required": ["chunk_id", "proposition", "subject", "state_kind", "proposed_bucket", "proposed_track", "track_description"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["proposals"],
    "additionalProperties": False,
}


SCHEMA_CONSOLIDATOR_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "reasoning": {"type": "string"},
                    "source": {"type": "string"},
                    "target_bucket": {"type": "string"},
                    "target_track": {"type": "string"},
                    "target_bucket_description": {"type": "string"},
                    "target_track_description": {"type": "string"},
                },
                "required": ["reasoning", "source", "target_bucket", "target_track", "target_bucket_description", "target_track_description"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["actions"],
    "additionalProperties": False,
}


_VAGUE_WORDS = set(
    "and of the personal life lifestyle daily current state states physical world event events general misc other "
    "planning plans plan intentions activities trajectory admin living aspirations goals misc information".split()
)


def _is_vague_bucket(name: str) -> bool:
    """A bucket must name an area of life; one built only from these words names none."""
    return all(word in _VAGUE_WORDS for word in name.split("_"))


def _leaf_name(value: Any) -> str:
    """The model sometimes writes `bucket/track` into a track field; the last segment is the track."""
    return _normalize_name(str(value or "").rsplit("/", 1)[-1])


class SchemaBuilderMixin(SchemaExpanderMixin):
    """Empty-start mode (CUPMEM_SCHEMA_MODE=empty): every bucket and track is created here from session text."""

    def _existing_pair(self, bucket: str, track: str) -> Optional[Tuple[str, str]]:
        """Resolve possibly garbled names to an existing track, using only exact and near-exact name evidence."""
        if is_valid_bucket_track(bucket, track):
            return bucket, track
        if is_valid_bucket_track(track, bucket):
            return track, bucket
        if parent_bucket_for_track(track):
            return parent_bucket_for_track(track), track
        cutoff = float(os.environ.get("CUPMEM_BUILD_NAME_SIM", "0.85"))
        names = [t for bs in _schemas().values() for t in bs.tracks]
        close = difflib.get_close_matches(track, names, n=1, cutoff=cutoff)
        return (parent_bucket_for_track(close[0]), close[0]) if close else None

    def _create_category(self, raw: Dict[str, Any], bucket: str, track: str, session_id: str) -> Tuple[Optional[Tuple[str, str]], str]:
        if not _NAME_RE.match(bucket or "") or not _NAME_RE.match(track or ""):
            return None, "unfiled:invalid_name"
        if not is_valid_bucket(bucket) and _is_vague_bucket(bucket):
            return None, f"unfiled:vague_bucket:{bucket}"
        registry = current_dynamic_schema()
        description = " ".join(str(raw.get("track_description", "")).split()) or str(raw.get("state_kind", "")).strip()
        if not description:
            return None, "unfiled:missing_track_description"
        duplicate_of = self._near_duplicate_track(track, description)
        if duplicate_of:
            kept_bucket, kept_track = duplicate_of.rsplit(":", 1)[0].split("/", 1)
            return (kept_bucket, kept_track), f"merged_near_duplicate:{duplicate_of}"
        outcome = "added_track"
        if not is_valid_bucket(bucket):
            bucket_description = " ".join(str(raw.get("bucket_description", "")).split()) or bucket.replace("_", " ")
            registry.add_bucket(bucket, bucket_description, session_id)
            outcome = "added_bucket_and_track"
        cardinality = str(raw.get("cardinality", "")).strip()
        registry.add_track(bucket, track, cardinality if cardinality in {"single", "multi"} else "multi", description, session_id)
        return (bucket, track), outcome

    def _file_decision(self, raw: Dict[str, Any], session_id: str) -> Tuple[Optional[Tuple[str, str]], str]:
        bucket = _normalize_name(raw.get("bucket"))
        track = _leaf_name(raw.get("track"))
        related = str(raw.get("related_track", "")).strip()
        if raw.get("updates_existing") is True and "/" in related:
            pair = self._existing_pair(*[_normalize_name(part) for part in related.split("/", 1)])
            if pair:  # An update must reach the old fact's track, whatever location was written down.
                return pair, "filed_with_updated_fact" if pair != (bucket, track) else "existing"
        pair = self._existing_pair(bucket, track)
        if pair:
            return pair, "existing" if pair == (bucket, track) else "repaired_to_existing"
        return self._create_category(raw, bucket, track, session_id)

    def _track_similarity(self, first, second) -> float:
        hits = self.embedding.rank(
            query_text=_track_text(first.name, first.description), candidates=[second],
            text_getter=lambda track: _track_text(track.name, track.description), top_k=1,
        )
        return float(hits[0]["score"]) if hits else 0.0

    def _apply_consolidation(self, action: Dict[str, Any], session_id: str, store, moved: Dict[Tuple[str, str], Tuple[str, str]]) -> str:
        registry = current_dynamic_schema()
        source_text = str(action.get("source", "")).strip()
        if "/" not in source_text:
            return "rejected:bad_source"
        source = tuple(_normalize_name(part) for part in source_text.split("/", 1))
        while source in moved:  # An earlier action in this batch already moved it.
            source = moved[source]
        if not is_valid_bucket_track(*source):
            return "rejected:unknown_source"
        bucket, track = _normalize_name(action.get("target_bucket")), _leaf_name(action.get("target_track"))
        target = (bucket, track)
        if target == source:
            return "no_change"
        if not _NAME_RE.match(bucket or "") or not _NAME_RE.match(track or ""):
            return "rejected:invalid_name"
        source_schema = registry.buckets[source[0]].tracks[source[1]]
        if is_valid_bucket_track(bucket, track):
            target_schema = registry.buckets[bucket].tracks[track]
            similarity = self._track_similarity(source_schema, target_schema)
            if similarity < float(os.environ.get("CUPMEM_BUILD_MERGE_SIM", "0.45")):
                return f"rejected:unrelated_merge:{similarity:.2f}"
            if target_schema.cardinality == "single" or source_schema.cardinality != target_schema.cardinality:
                # A merged track holds several kinds of value, so it can no longer replace on write.
                registry.remove_track(bucket, track)
                if not is_valid_bucket(bucket):
                    registry.add_bucket(bucket, bucket.replace("_", " "), session_id)
                registry.add_track(bucket, track, "multi", target_schema.description, session_id)
            outcome = "merged"
        else:
            if parent_bucket_for_track(track) not in ("", source[0]):
                return "rejected:track_name_exists_elsewhere"
            if not is_valid_bucket(bucket) and _is_vague_bucket(bucket):
                return "rejected:vague_bucket"
            if not is_valid_bucket(bucket):
                description = " ".join(str(action.get("target_bucket_description", "")).split()) or bucket.replace("_", " ")
                registry.add_bucket(bucket, description, session_id)
            description = " ".join(str(action.get("target_track_description", "")).split()) or source_schema.description
            registry.add_track(bucket, track, source_schema.cardinality, description, session_id)
            outcome = "renamed_or_moved"
        registry.remove_track(*source)
        store.relabel_track(source, target)
        moved[source] = target
        return outcome

    def consolidate_schema(self, *, session_id: str, session_index: int, store) -> List[Dict[str, Any]]:
        """Every few sessions the model reviews the whole taxonomy and merges, renames or moves tracks."""
        every = int(os.environ.get("CUPMEM_BUILD_CONSOLIDATE_EVERY", "4"))
        if not getattr(self, "empty_schema", False) or every <= 0 or session_index == 0 or session_index % every:
            return []
        registry = current_dynamic_schema()
        if len(registry.learned_tracks()) < int(os.environ.get("CUPMEM_BUILD_CONSOLIDATE_MIN_TRACKS", "4")):
            return []
        payload = self.llm.call_json_with_schema(
            SCHEMA_CONSOLIDATOR_PROMPT,
            json.dumps({"bucket_track_schema": self.schema_text, "track_occupancy": self._track_occupancy(store)}, ensure_ascii=False, indent=2),
            json_schema=SCHEMA_CONSOLIDATOR_JSON_SCHEMA,
            schema_name="schema_consolidate",
            extra_meta={"phase": "schema_consolidator", "session_id": session_id},
            extra_request_kwargs={"temperature": float(os.environ.get("CUPMEM_SCHEMA_TEMPERATURE", "0.3"))},
        )
        moved: Dict[Tuple[str, str], Tuple[str, str]] = {}
        return [
            {**action, "outcome": self._apply_consolidation(action, session_id, store, moved),
             "target": f"{_normalize_name(action.get('target_bucket'))}/{_leaf_name(action.get('target_track'))}"}
            for action in maybe_dict_list(payload.get("actions", []))
        ]

    def _propose_states(self, *, session_id: str, valid_chunks: List[SessionChunk]) -> Dict[str, Dict[str, Any]]:
        """The model labels each chunk from its text alone, before any memory category is shown."""
        payload = self.llm.call_json_with_schema(
            STATE_PROPOSER_PROMPT,
            json.dumps({"chunks": [{"chunk_id": chunk.chunk_id, "text": chunk.text} for chunk in valid_chunks]}, ensure_ascii=False, indent=2),
            json_schema=STATE_PROPOSER_JSON_SCHEMA,
            schema_name="state_proposal",
            extra_meta={"phase": "state_proposer", "session_id": session_id},
            extra_request_kwargs={"temperature": float(os.environ.get("CUPMEM_SCHEMA_TEMPERATURE", "0.3"))},
        )
        return {str(raw.get("chunk_id", "")).strip(): raw for raw in maybe_dict_list(payload.get("proposals", []))}

    def _candidate_tracks(self, chunk: SessionChunk, proposal: Dict[str, Any], store_view) -> List[Dict[str, Any]]:
        """Existing tracks nearest to the chunk and its proposal, judged by what they hold as well as by their names."""
        tracks = [(b, t, ts) for b, bs in _schemas().items() for t, ts in bs.tracks.items()]
        if not tracks:
            return []
        values = {key: [item.value for item in items] for key, items in store_view.active_items.items()}

        def track_text(track) -> str:
            return " ".join([_track_text(track[1], track[2].description), *values.get((track[0], track[1]), [])[-5:]])

        query = " ".join([chunk.text, *(str(proposal.get(k, "")) for k in ("proposition", "subject", "state_kind", "track_description"))])
        ranked = self.embedding.rank(query_text=query, candidates=tracks, text_getter=track_text,
                                     top_k=int(os.environ.get("CUPMEM_BUILD_CANDIDATES", "5")))
        return [
            {"track": f"{hit['item'][0]}/{hit['item'][1]}", "description": hit["item"][2].description,
             "holds": [self._preview_text(v) for v in values.get((hit["item"][0], hit["item"][1]), [])[-3:]]}
            for hit in ranked
        ]

    def _neutral_builder_payload(self, *, session_id: str, valid_chunks: List[SessionChunk], store_view, proposals: Dict[str, Dict[str, Any]]) -> str:
        buckets = [f"{name}: {schema.description}" for name, schema in _schemas().items()]
        return json.dumps({
            "session_id": session_id,
            "bucket_track_schema": buckets,
            "valid_chunks": [
                {"chunk_id": chunk.chunk_id, "text": chunk.text, "own_proposal": proposals.get(chunk.chunk_id, {}),
                 "candidate_tracks": self._candidate_tracks(chunk, proposals.get(chunk.chunk_id, {}), store_view)}
                for chunk in valid_chunks
            ],
        }, ensure_ascii=False, indent=2)

    def _call_schema_builder(self, *, session_id: str, valid_chunks: List[SessionChunk], store_view, attempt: int, feedback: List[str],
                             proposals: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
        if proposals is not None:
            user_payload = self._neutral_builder_payload(session_id=session_id, valid_chunks=valid_chunks, store_view=store_view, proposals=proposals)
        else:
            user_payload = self._build_schema_expander_payload(session_id=session_id, valid_chunks=valid_chunks, store_view=store_view)
        if feedback:
            user_payload = json.dumps({**json.loads(user_payload), "rejected_last_attempt": feedback}, ensure_ascii=False, indent=2)
        return self.llm.call_json_with_schema(
            SCHEMA_BUILDER_PROMPT,
            user_payload,
            json_schema=SCHEMA_BUILDER_JSON_SCHEMA,
            schema_name="schema_build",
            extra_meta={"phase": "schema_builder", "session_id": session_id, "attempt": attempt},
            extra_request_kwargs={"temperature": float(os.environ.get("CUPMEM_SCHEMA_TEMPERATURE", "0.3"))},
        )

    def _nearest_track(self, chunk: SessionChunk) -> Optional[Tuple[str, str]]:
        candidates = [(b, t, ts) for b, bs in _schemas().items() for t, ts in bs.tracks.items()]
        if not candidates:
            return None
        ranked = self.embedding.rank(
            query_text=chunk.text, candidates=candidates,
            text_getter=lambda c: f"{c[1].replace('_', ' ')}: {c[2].description}", top_k=1,
        )
        return (ranked[0]["item"][0], ranked[0]["item"][1]) if ranked else None

    def build_schema(self, *, session_id: str, valid_chunks: List[SessionChunk], store_view) -> Dict[str, Any]:
        chunk_map = {chunk.chunk_id: chunk for chunk in valid_chunks}
        added_before = len(current_dynamic_schema().added)
        filed: Dict[str, Tuple[str, str]] = {}
        decision_logs: List[Dict[str, Any]] = []
        raw_payloads: List[Dict[str, Any]] = []
        # A chunk the model left out, or whose names could not be used, gets one more call on its own.
        feedback: List[str] = []
        proposals = self._propose_states(session_id=session_id, valid_chunks=valid_chunks) if getattr(self, "neutral_prompts", False) else None
        for attempt in range(3):
            pending = [chunk for chunk in valid_chunks if chunk.chunk_id not in filed]
            if not pending:
                break
            payload = self._call_schema_builder(session_id=session_id, valid_chunks=pending, store_view=store_view, attempt=attempt, feedback=feedback, proposals=proposals)
            raw_payloads.append(payload)
            feedback = []
            for raw in maybe_dict_list(payload.get("decisions", [])):
                chunk_id = str(raw.get("chunk_id", "")).strip()
                chunk = chunk_map.get(chunk_id)
                if chunk is None or chunk_id in filed:
                    decision_logs.append({**raw, "outcome": "ignored:unknown_or_repeated_chunk", "attempt": attempt})
                    continue
                pair, outcome = self._file_decision(raw, session_id)
                decision_logs.append({**raw, "outcome": outcome, "attempt": attempt, "filed_as": "/".join(pair) if pair else ""})
                if pair:
                    filed[chunk_id] = pair
                elif outcome.startswith("unfiled:vague_bucket"):
                    feedback.append(f"Bucket `{outcome.rsplit(':', 1)[-1]}` was rejected: it names no specific area of life. Choose a specific area of life for {chunk_id}.")
        for chunk in valid_chunks:
            if chunk.chunk_id not in filed:
                pair = self._nearest_track(chunk)
                decision_logs.append({"chunk_id": chunk.chunk_id, "outcome": "fallback_nearest_track" if pair else "unfiled",
                                      "filed_as": "/".join(pair) if pair else ""})
                if pair:
                    filed[chunk.chunk_id] = pair
        for chunk_id, pair in filed.items():
            chunk_map[chunk_id].candidate_bucket_tracks = [BucketTrackRef(bucket=pair[0], local_track=pair[1])]
        return {
            "raw_payload": raw_payloads[0] if len(raw_payloads) == 1 else {"attempts": raw_payloads},
            "decision_logs": decision_logs,
            "added": current_dynamic_schema().added[added_before:],
        }
