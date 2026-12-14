"""Compare a second offline run against all held-out aggregate reports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmarks.matrix import PROFILES


def compare(first, second):
    different = [
        key
        for key in first
        if key not in {"performance", "head", "dirty", "processor", "os"}
        and first[key] != second.get(key)
    ]
    if different:
        raise ValueError(f"Reproduction failed for {first['engine']} in {different}")
    return {"first": first["performance"], "repeat": second["performance"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("repeat", type=Path)
    args = parser.parse_args()
    results = Path(__file__).parent / "results"
    report = {}
    for file in sorted(results.glob("holdout-*.json")):
        first = json.loads(file.read_text("utf8"))
        second = json.loads((args.repeat / file.name).read_text("utf8"))
        report[file.stem] = compare(first, second)
    if set(report) != {f"holdout-{profile}" for profile in PROFILES}:
        raise SystemExit("Incomplete holdout reports")
    print(json.dumps(report, indent=2))
