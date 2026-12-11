"""Evidence-grounded direct slots; no dependency graph or inferred consequences."""
from datetime import datetime, timezone
import re

from .data import parse_time


def normalized(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def contains(text, literal):
    return (" " + normalized(literal) + " ") in (" " + normalized(text) + " ")


def effective_time(value, naive_timezone=None):
    """Parse only explicitly dated literals. Never supply a missing year/timezone."""
    if value is None:
        return None
    try:
        return parse_time(value, naive_timezone)
    except ValueError:
        pass
    zoned = value.strip().endswith(" UTC")
    text = value.strip()[:-4] if zoned else value.strip()
    for fmt in ("%B %d, %Y, at %H:%M", "%B %d, %Y at %H:%M", "%B %d, %Y"):
        try:
            result = datetime.strptime(text, fmt)
            return result.replace(tzinfo=timezone.utc) if zoned or naive_timezone == "UTC" else result
        except ValueError:
            pass
    return None


AMBIGUOUS = re.compile(r"\b(if|when|unless|not|never|cannot|can't|don't|doesn't|didn't|isn't|wasn't|"
                       r"maybe|might|may(?!\s+\d{1,2},\s+\d{4})|could|would|think|believe|said|says|reported by|according to|"
                       r"probably|apparently|possibly|allegedly|sometimes|usually|and|or|while)\b|;", re.I)
SINGLE = re.compile(r"\b(exactly one|only one|sole|single|one\b.*\bat a time|unique)\b", re.I)
REPLACEMENT = re.compile(r"\b(replaces?|replaced|replacing|instead of|takes? over from|succeeds?|changed from)\b", re.I)


def validate_slot(raw, text, evidence_ids, bank, complete):
    """Model annotations are proposals. Require literal identity/value/proof anchors.

    This checks grounding and conservative eligibility, not general semantic correctness.
    Keys/scope alone, or a bare model single-valued flag, never authorize supersession.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("atomic") is not True or raw.get("certainty") != "direct":
        raise ValueError("Slot requires an atomic direct assignment")
    if not complete or len(re.split(r"(?<=[.!?])\s+", text.strip())) != 1 or AMBIGUOUS.search(text):
        raise ValueError("Compound, qualified or incomplete assignment remains nonreplaceable")
    parts = {}
    for name in ("entity", "attribute", "scope", "value"):
        value = raw.get(name)
        if not isinstance(value, str) or not normalized(value):
            raise ValueError("Slot identity/value must be nonempty strings")
        parts[name] = value
    qualifiers = raw.get("qualifiers", {})
    if not isinstance(qualifiers, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not normalized(v) for k, v in qualifiers.items()):
        raise ValueError("Slot qualifiers must map names to literal strings")
    refs = raw.get("identity_evidence_ids", evidence_ids)
    if not isinstance(refs, list) or not refs or any(not isinstance(i, str) or i not in bank for i in refs):
        raise ValueError("Unknown slot identity evidence")
    identity_text = "\n".join(bank[i]["text"] for i in refs)
    if any(not contains(identity_text, value) for value in [parts["entity"], parts["attribute"], parts["scope"], *qualifiers.values()]):
        raise ValueError("Slot identity/qualifiers lack literal public evidence")
    if not contains(text, parts["value"]):
        raise ValueError("Assigned value absent from direct assignment quote")
    if not contains(text, parts["attribute"]):
        raise ValueError("Assignment sentence must name its slot attribute")
    slot = {**parts, "qualifiers": dict(qualifiers), "identity_evidence_ids": list(refs),
            "cardinality_evidence": None, "replacement_evidence": None,
            "basis": "evidence_grounded_atomic_slot_v2"}
    cardinality = raw.get("cardinality_evidence")
    replacement = raw.get("replacement_evidence")
    if cardinality is not None:
        if not isinstance(cardinality, dict):
            raise ValueError("Malformed single-valued evidence")
        ref, quote = cardinality.get("evidence_id"), cardinality.get("quote")
        if not isinstance(ref, str) or ref not in bank or not isinstance(quote, str) or not quote or quote not in bank[ref]["text"] or not SINGLE.search(quote):
            raise ValueError("Single-valued slot needs a quoted exclusivity declaration")
        if not contains(quote, parts["attribute"]):
            raise ValueError("Exclusivity declaration does not name the slot attribute")
        if any(not contains(bank[ref]["text"], v) for v in [parts["entity"], parts["scope"], *qualifiers.values()]):
            raise ValueError("Exclusivity declaration has a different/unproven scope")
        slot["cardinality_evidence"] = dict(cardinality)
    if replacement is not None:
        if not isinstance(replacement, dict):
            raise ValueError("Malformed direct replacement evidence")
        ref, quote, previous = replacement.get("evidence_id"), replacement.get("quote"), replacement.get("old_value")
        if (not isinstance(ref, str) or ref not in evidence_ids or not isinstance(quote, str) or quote != text
                or not REPLACEMENT.search(quote) or not isinstance(previous, str) or not normalized(previous)
                or not contains(quote, previous) or not contains(quote, parts["value"])):
            raise ValueError("Replacement needs a direct quote naming old and new values")
        # A quoted handoff must support the direction, not merely contain both names.
        # Unsupported phrasing stays nonreplaceable; this is not a contradiction judge.
        quoted = normalized(quote)
        new_value, old_value = normalized(parts["value"]), normalized(previous)
        directional = (re.search(r"\b" + re.escape(new_value) + r"\b.*\b(?:replaces?|replaced|replacing|instead of|takes? over from|succeeds?)\b.*\b" + re.escape(old_value) + r"\b", quoted)
                       or re.search(r"\bchanged from\s+" + re.escape(old_value) + r"\s+to\s+" + re.escape(new_value) + r"\b", quoted))
        if not directional:
            raise ValueError("Replacement quote does not ground the proposed old-to-new direction")
        slot["replacement_evidence"] = dict(replacement)
    return slot


def identity(slot):
    return (normalized(slot["entity"]), normalized(slot["attribute"]), normalized(slot["scope"]),
            tuple(sorted((k.casefold(), normalized(v)) for k, v in slot["qualifiers"].items())))


def can_supersede(new, old):
    if not new or not old or identity(new) != identity(old) or normalized(new["value"]) == normalized(old["value"]):
        return False
    replacement = new.get("replacement_evidence")
    if replacement is not None:
        return normalized(replacement["old_value"]) == normalized(old["value"])
    return bool(new.get("cardinality_evidence") or old.get("cardinality_evidence"))
