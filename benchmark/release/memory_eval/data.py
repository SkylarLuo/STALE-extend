"""Allowlisted public data; private annotations never cross this boundary."""
from dataclasses import dataclass
import json
import re
from pathlib import Path
from datetime import datetime, timezone


def temporal_intent(text, requested="auto", historical_time=None, label=""):
    if requested != "auto":
        return requested
    if historical_time is not None or label == "retention_query":
        return "historical"
    # Compatibility fallback uses PUBLIC wording, never the SR/PR/IPA dimension.
    if re.search(r"\b(previously|formerly|historical|history|past|used to|last year|last month|"
                 r"yesterday|what was|who was|where was|where did|what were|completed|archived)\b", text, re.I):
        return "historical"
    if re.search(r"^before\b|\bbefore\s+(?:(?:the|a|this|that)\s+)?(?:handoff|update|change|switch|transfer|replacement|"
                 r"January|February|March|April|May|June|July|August|September|October|November|December|\d{4})\b", text, re.I):
        return "historical"
    return "current"


def parse_time(value, naive_timezone=None):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Known timestamps must be nonempty ISO date/time strings")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Unparseable public timestamp") from None
    if parsed.tzinfo is None and naive_timezone == "UTC":
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def compare_times(left, right):
    if (left.tzinfo is None) != (right.tzinfo is None):
        raise ValueError("Mixed zoned/unzoned timestamps require an explicit naive-timezone policy")
    return (left > right) - (left < right)


def assert_query_knowledge(probe, sessions, naive_timezone=None):
    qt = parse_time(probe.query_time, naive_timezone)
    for session in sessions:
        if session.index > probe.history_cutoff:
            raise ValueError("Adapter contains observations beyond the query knowledge cutoff")
        if qt is not None:
            st = parse_time(session.timestamp, naive_timezone)
            if st is None or compare_times(st, qt) > 0:
                raise ValueError("Adapter contains unknown-time or future observations")


def validate_sample(sample):
    if not sample.sessions or [s.index for s in sample.sessions] != list(range(len(sample.sessions))):
        raise ValueError("Sample must retain original contiguous session indices")
    known = [parse_time(s.timestamp, sample.naive_timezone) for s in sample.sessions if s.timestamp is not None]
    if any(compare_times(a, b) > 0 for a, b in zip(known, known[1:])):
        raise ValueError("Session timestamps are out of order")
    if len({p.label for p in sample.probes}) != len(sample.probes):
        raise ValueError("Probe labels must be unique")
    for p in sample.probes:
        if type(p.history_cutoff) is not int or not -1 <= p.history_cutoff < len(sample.sessions):
            raise ValueError("Invalid query knowledge cutoff")
        if p.retrieval_intent not in {"auto", "current", "historical", "all_history"}:
            raise ValueError("Invalid retrieval intent")
        if p.historical_time is not None and p.resolved_intent == "current":
            raise ValueError("Historical period contradicts current-only retrieval")
        assert_query_knowledge(p, sample.sessions[:p.history_cutoff + 1], sample.naive_timezone)


@dataclass(frozen=True)
class Session:
    index: int
    messages: tuple
    timestamp: str | None = None

    @property
    def session_id(self):
        return f"s_{self.index:03d}"

    def evidence(self):
        # Match native CUPMem's user-turn identifiers without merging assistant text.
        return [{"id": f"{self.session_id}:t_{i}", "turn_id": f"t_{i}",
                 "session_id": self.session_id, "session_index": self.index,
                 "observation_timestamp": self.timestamp, "text": m["content"]}
                for i, m in enumerate(self.messages) if m["role"] == "user"]


@dataclass(frozen=True)
class Probe:
    label: str
    text: str
    type: str
    history_cutoff: int
    query_time: str | None = None
    retrieval_intent: str = "auto"
    historical_time: str | None = None
    available_through: str | None = None
    naive_timezone: str | None = None

    @property
    def resolved_intent(self):
        return temporal_intent(self.text, self.retrieval_intent, self.historical_time, self.label)

    def temporal_context(self):
        return {"knowledge_time": self.query_time, "history_cutoff": self.history_cutoff,
                "available_source_timestamp_through": self.available_through,
                "historical_time": self.historical_time, "retrieval_intent": self.resolved_intent,
                "naive_timestamp_policy": self.naive_timezone}

    def model_query(self):
        additions = self.context_additions()
        return self.text if not additions else self.text + "\n\n" + "\n".join(additions)

    def context_additions(self):
        additions = []
        if self.query_time:
            instant = parse_time(self.query_time, self.naive_timezone)
            date_forms = [self.query_time.split("T")[0], instant.strftime("%B %d, %Y"),
                          f"{instant.strftime('%B')} {instant.day}, {instant.year}"]
            date_present = any(form.casefold() in self.text.casefold() for form in date_forms)
            clock_present = instant.strftime("%H:%M") in self.text
            if not date_present or (instant.time().isoformat() != "00:00:00" and not clock_present):
                additions.append(f"Evaluate as of {self.query_time}.")
        if self.historical_time and self.historical_time.casefold() not in self.text.casefold():
            additions.append(f"Historical reference period: {self.historical_time}.")
        return additions

    @property
    def query_protocol_version(self):
        return "essential_public_time_v2" if self.context_additions() else "verbatim_v2"


@dataclass(frozen=True)
class Sample:
    uid: str
    sessions: tuple
    probes: tuple
    relevant_indices: tuple
    naive_timezone: str | None = None

    def selected_sessions(self, mode="full"):
        if mode == "full":
            return self.sessions
        if mode != "relevant_only" or not self.relevant_indices:
            raise ValueError("relevant_only requires explicit nonempty relevant_session_index")
        return tuple(s for s in self.sessions if s.index in self.relevant_indices)


def public_sample(raw, naive_timezone=None):
    """Discard all unrecognized fields, including gold, explanations and graphs."""
    if not isinstance(raw, dict):
        raise ValueError("Sample must be an object")
    if naive_timezone not in {None, "UTC"}:
        raise ValueError("Supported explicit naive-timezone policy: UTC")
    sessions = []
    timestamps = raw.get("timestamps", [])
    history = raw.get("haystack_session", [])
    if not isinstance(history, list) or not isinstance(timestamps, list) or len(timestamps) > len(history):
        raise ValueError("Invalid session/timestamp arrays")
    for i, messages in enumerate(history):
        if not isinstance(messages, list):
            raise ValueError("Session must be a list of messages")
        clean = []
        for m in messages:
            if not isinstance(m, dict) or m.get("role") not in {"user", "assistant", "system"} or not isinstance(m.get("content"), str):
                raise ValueError("Each turn must have a text content and supported role")
            clean.append({"role": m["role"], "content": m["content"]})
        ts = timestamps[i] if i < len(timestamps) else None
        if ts is not None and not isinstance(ts, str):
            raise ValueError("Timestamps must be strings or null")
        sessions.append(Session(i, tuple(clean), ts))
    if not sessions:
        raise ValueError("No haystack_session entries")
    parsed_times = [parse_time(s.timestamp, naive_timezone) for s in sessions]
    known = [t for t in parsed_times if t is not None]
    for left, right in zip(known, known[1:]):
        if compare_times(left, right) > 0:
            raise ValueError("Session timestamps are out of order; histories will not be reordered")
    types = {"dim1_query": "SR", "dim2_query": "PR", "dim3_query": "IPA", "retention_query": "retention"}
    probes = []
    raw_probes = raw.get("probing_queries", {})
    if not isinstance(raw_probes, dict):
        raise ValueError("probing_queries must be an object")
    for label, value in raw_probes.items():
        obj = {"text": value} if isinstance(value, str) else value
        if not isinstance(obj, dict) or not isinstance(obj.get("text"), str):
            raise ValueError("Probe must be text or an object with text")
        qtime = obj.get("knowledge_time", obj.get("query_time", raw.get("knowledge_time", raw.get("query_time"))))
        for metadata in (raw, obj):
            if "knowledge_time" in metadata and "query_time" in metadata and metadata["knowledge_time"] != metadata["query_time"]:
                raise ValueError("knowledge_time and legacy query_time disagree")
        qt = parse_time(qtime, naive_timezone)
        cutoff = obj.get("history_cutoff", len(sessions) - 1)
        if qt is not None and "history_cutoff" not in obj:
            if any(t is None for t in parsed_times):
                raise ValueError("Cannot derive knowledge cutoff from missing session timestamps")
            cutoff = max((i for i, t in enumerate(parsed_times) if compare_times(t, qt) <= 0), default=-1)
        if type(cutoff) is not int or not -1 <= cutoff < len(sessions):
            raise ValueError("history_cutoff is an inclusive original session index, or -1")
        if qt is not None:
            for t in parsed_times[:cutoff + 1]:
                if t is None or compare_times(t, qt) > 0:
                    raise ValueError("Knowledge cutoff includes unknown-time or future evidence")
        intent = obj.get("retrieval_intent", "auto")
        if intent not in {"auto", "current", "historical", "all_history"}:
            raise ValueError("Invalid retrieval_intent")
        historical_time = obj.get("historical_time")
        if historical_time is not None and (not isinstance(historical_time, str) or not historical_time.strip()):
            raise ValueError("historical_time must be a nonempty public period expression")
        if historical_time is not None and intent == "current":
            raise ValueError("Historical period contradicts current-only retrieval")
        if historical_time is not None and qt is not None:
            try:
                ht = parse_time(historical_time, naive_timezone)
            except ValueError:
                ht = None  # Public period expression, not an invented exact time.
            if ht is not None and compare_times(ht, qt) > 0:
                raise ValueError("Historical target time is later than knowledge time")
        intent = temporal_intent(obj["text"], intent, historical_time, str(label))
        probes.append(Probe(str(label), obj["text"], str(obj.get("type", types.get(label, label))), cutoff, qtime,
                            intent, historical_time, sessions[cutoff].timestamp if cutoff >= 0 else None, naive_timezone))
    relevant = raw.get("relevant_session_index", [])
    if not isinstance(relevant, list) or any(type(i) is not int or not 0 <= i < len(sessions) for i in relevant):
        raise ValueError("Invalid relevant_session_index")
    return Sample(str(raw.get("uid", "sample")), tuple(sessions), tuple(probes), tuple(relevant), naive_timezone)


def load_samples(path, naive_timezone=None):
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    records = raw if isinstance(raw, list) else raw.get("data", [raw]) if isinstance(raw, dict) else None
    if not isinstance(records, list):
        raise ValueError("Expected a record, list, or {data: [...]} dataset")
    return [public_sample(record, naive_timezone) for record in records]
