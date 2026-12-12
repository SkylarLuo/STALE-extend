"""Read one multi-hop input file and build the question text each system is asked.

A probe's question is its text; when the text does not already state the evaluation time (or the historical period),
one line is appended: "Evaluate as of <time>." / "Historical reference period: <period>." Every system (plain LLM,
CUP-Mem, CM2, A-Mem, Mem0, LightMem) gets exactly this text. Gold is in a separate folder and never read here.
"""
import json
from datetime import datetime, timezone
from pathlib import Path


def _time(value, naive_timezone):
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None and naive_timezone == "UTC" else t


def question(raw, probe):
    obj = probe if isinstance(probe, dict) else {"text": probe}
    text = obj["text"]
    when = obj.get("knowledge_time", obj.get("query_time", raw.get("knowledge_time", raw.get("query_time"))))
    extra = []
    if when:
        t = _time(when, raw.get("naive_timezone"))
        dates = [when.split("T")[0], t.strftime("%B %d, %Y"), f"{t.strftime('%B')} {t.day}, {t.year}"]
        has_date = any(d.casefold() in text.casefold() for d in dates)
        if not has_date or (t.time().isoformat() != "00:00:00" and t.strftime("%H:%M") not in text):
            extra.append(f"Evaluate as of {when}.")
    hist = obj.get("historical_time")
    if hist and hist.casefold() not in text.casefold():
        extra.append(f"Historical reference period: {hist}.")
    return text + "\n\n" + "\n".join(extra) if extra else text


def load(path):
    """-> (raw record, {probe label: question text})"""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return raw, {label: question(raw, p) for label, p in raw["probing_queries"].items()}
