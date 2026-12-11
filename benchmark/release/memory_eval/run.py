"""Current environment reader; legacy CLI intentionally excluded."""
import os
from pathlib import Path

def read_environment(path):
    # Read-only; process environment wins. Never serialize credentials into a manifest.
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
    names = ("TARGET_MODEL", "OPENAI_API_KEY", "OPENAI_BASE_URL")
    values = [os.environ.get(name, "").strip() for name in names]
    if not all(values):
        raise ValueError("Configure TARGET_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL")
    return values
