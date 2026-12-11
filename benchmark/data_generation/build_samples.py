"""Build one public JSON per updated/no-update history, with embedded probes.

Example from the workspace root:
    python -B benchmark/data_generation/build_samples.py --scenarios memory_eval/datasets_from_gemini --pool screened.json --count 10 --output prepared_d10

Pass multiple pool files in order if needed. The builder takes the first N
screened conversations and shuffles them once. It inserts them into the updated
layout and derives the matched control by removing O7. Use --count 0 for
evidence-only samples. Private gold is copied intact into a separate directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import shutil
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path

if __package__:
    from .validate_sample import VARIANTS, check_public_bundle, clock, digest, load_bundle, require
else:
    from validate_sample import VARIANTS, check_public_bundle, clock, digest, load_bundle, require


VERSION = "paired_distractor_samples_v1"
GOLD_SUFFIX = "_depth4_private_gold.json"


def case_folders(paths):
    cases = set()
    for path in paths:
        require(path.is_dir(), f"Expected a scenario folder or corpus directory: {path}")
        cases.update(p.parent.resolve() for p in path.rglob("*_depth4_evidence_only.json"))
    require(cases, "No five-file scenario bundles found.")
    return sorted(cases)


def read_pool(paths, count, seed):
    selected = []
    for path in paths:
        data = path.read_bytes()
        pool = json.loads(data)
        require(isinstance(pool, list), f"Expected a JSON list of screened conversations: {path}")
        for index, session in enumerate(pool[:count - len(selected)]):
            require(isinstance(session, list) and session and all(
                isinstance(turn, dict) and turn.get("role") in {"user", "assistant"}
                and isinstance(turn.get("content"), str) and turn["content"].strip() for turn in session
            ), f"Invalid distractor at {path}:{index}")
            turns = [{key: turn[key] for key in ("role", "content")} for turn in session]
            selected.append((turns, {"pool": str(path), "pool_sha256": hashlib.sha256(data).hexdigest(),
                                     "pool_index": index, "session_sha256": digest(turns)}))
        if len(selected) == count:
            break
    require(len(selected) == count, f"Pool has {len(selected)} sessions; requested {count}.")
    require(len({meta["session_sha256"] for _, meta in selected}) == count,
            "Selected distractor conversations must be distinct across pools.")
    random.Random(seed).shuffle(selected)
    return selected


def gap_timestamps(left, right, count):
    # Work in integer microseconds so tight gaps cannot produce duplicate clocks.
    span = (right - left) // timedelta(microseconds=1)
    require(span > count, "A history gap is too short to place the requested distractors.")
    for rank in range(1, count + 1):
        timestamp = left + timedelta(microseconds=span * rank // (count + 1))
        precision = "minutes" if timestamp.second == timestamp.microsecond == 0 else "auto"
        yield timestamp.replace(tzinfo=None).isoformat(sep=" ", timespec=precision)


def build_layout(record, selected):
    dates = [clock(t, session=True) for t in record["timestamps"]]
    query = clock(record["query_time"])
    evidence = record["haystack_session"]
    evidence_hashes = {digest(session) for session in evidence}
    require(not any(meta["session_sha256"] in evidence_hashes for _, meta in selected),
            f"{record['scenario_id']}: distractor pool includes a copy of a project evidence session")
    # The offset is either the original observation index or the shuffled pool index.
    history, times, layout = [], [], []
    groups = [[] for _ in range(len(dates) + 1)]
    for index, (turns, _) in enumerate(selected):
        gap = (2 * index + 1) * len(groups) // (2 * len(selected))
        groups[gap].append((index, turns))
    for gap, distractors in enumerate(groups):
        if distractors:
            left = dates[gap - 1] if gap else dates[0] - timedelta(days=1)
            right = dates[gap] if gap < len(dates) else query
            for (index, turns), timestamp in zip(distractors, gap_timestamps(left, right, len(distractors))):
                history.append(turns)
                times.append(timestamp)
                layout.append(("distractor", index))
        if gap < len(dates):
            history.append([{key: turn[key] for key in ("role", "content")} for turn in evidence[gap]])
            times.append(record["timestamps"][gap])
            layout.append(("evidence", gap))
    return history, times, layout


def public_record(source, probes, history, times, layout, variant):
    evidence_map = {index: pos for pos, (kind, index) in enumerate(layout) if kind == "evidence"}
    distractor_map = {index: pos for pos, (kind, index) in enumerate(layout) if kind == "distractor"}
    embedded = {
        p["label"]: {**{key: p[key] for key in ("text", "type", "query_time", "retrieval_intent")},
                     "historical_time": p.get("historical_time"), "naive_timezone": "UTC",
                     "available_through": times[-1], "history_cutoff": len(history) - 1}
        for p in probes
    }
    record = {
        "scenario_id": source["scenario_id"],
        "variant_id": variant,
        "naive_timezone": "UTC",
        "query_time": source["query_time"],
        "timestamps": times,
        "haystack_session": history,
        "relevant_session_index": [evidence_map[index] for index in source["relevant_session_index"]],
        "probing_queries": embedded,
    }
    record["uid"] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{VERSION}:{source['uid']}:{digest(record)}"))
    return record, {"source_uid": source["uid"], "output_uid": record["uid"],
                    "evidence_to_session_index": evidence_map, "distractor_to_session_index": distractor_map}


def prepare_case(folder, selected):
    bundle = load_bundle(folder)
    check_public_bundle(bundle)
    updated = bundle["updated"][0]
    case_name = updated["scenario_id"].lower()
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]*", case_name),
            f"Scenario ID cannot be used in an output filename: {updated['scenario_id']}")
    history, times, layout = build_layout(updated, selected)
    control_indices = [i for i, item in enumerate(layout) if item != ("evidence", 7)]
    records = {}
    for variant in VARIANTS:
        indices = range(len(history)) if variant == "updated" else control_indices
        records[variant] = public_record(
            bundle[variant][0], bundle[f"{variant}_probes"], [history[i] for i in indices],
            [times[i] for i in indices], [layout[i] for i in indices], variant,
        )
    (gold,) = folder.glob(f"*{GOLD_SUFFIX}")
    return case_name, records, gold


def write_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def build(paths, pool_paths, count, seed, destination):
    require(count >= 0, "--count must be nonnegative.")
    require(not destination.exists(), f"Output already exists: {destination}")
    selected = read_pool(pool_paths, count, seed) if count else []
    manifest = {"version": VERSION, "count": count, "seed": seed,
                "distractors_in_shuffled_order": [meta for _, meta in selected], "scenarios": {}}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "bundle"
        (staged / "samples").mkdir(parents=True)
        (staged / "gold").mkdir()
        for folder in case_folders(paths):
            name, records, gold = prepare_case(folder, selected)
            require(name not in manifest["scenarios"], f"Duplicate scenario ID: {name}")
            gold_path = f"gold/{name}{GOLD_SUFFIX}"
            shutil.copyfile(gold, staged / gold_path)
            entry = {"source_folder": str(folder), "source_gold": gold.name, "gold": gold_path,
                     "gold_sha256": hashlib.sha256(gold.read_bytes()).hexdigest(), "variants": {}}
            for variant, (record, metadata) in records.items():
                path = f"samples/{name}_{variant}_d{count:02d}.json"
                write_json(staged / path, record)
                entry["variants"][variant] = {**metadata, "file": path}
            manifest["scenarios"][name] = entry
        write_json(staged / "manifest.json", manifest)
        require(not destination.exists(), f"Output already exists: {destination}")
        staged.rename(destination)
    return len(manifest["scenarios"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", nargs="+", required=True, type=Path, help="Five-file bundles or corpus directories.")
    parser.add_argument("--pool", nargs="+", default=[], type=Path, help="Screened conversation JSON files, in order.")
    parser.add_argument("--count", required=True, type=int, help="Distractors per history.")
    parser.add_argument("--seed", default=20261120, type=int, help="Shared shuffle seed.")
    parser.add_argument("--output", required=True, type=Path, help="New output directory.")
    args = parser.parse_args(argv)
    try:
        count = build(args.scenarios, args.pool, args.count, args.seed, args.output)
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Built {count * 2} public histories with {args.count} distractors each in {args.output}.")


if __name__ == "__main__":
    main()
