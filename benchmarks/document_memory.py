"""Measure incremental Python allocations for a streaming CSV export."""

from __future__ import annotations

import csv
import gc
import tempfile
import tracemalloc
from pathlib import Path

from cloakix import Masker
from cloakix.documents import FilePolicy, mask_file
from cloakix.gateway import Policy


def measure(rows: int, folder: Path, detector: Policy) -> int:
    source = folder / f"source-{rows}.csv"
    output = folder / f"masked-{rows}.csv"
    payload = "X" * 4096
    with source.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["row", "id", "notes", "padding"])
        for i in range(rows):
            writer.writerow([i, f"id-{i}", f"record {i}@example.org", payload])

    fields = FilePolicy(scan=("notes",), redact=("id",), link=True)
    gc.collect()
    tracemalloc.start()
    try:
        report = mask_file(source, output, policy=detector, fields=fields)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert report.records == rows and report.replacements == 2 * rows
    with output.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        count = 0
        for i, row in enumerate(reader):
            assert row["row"] == str(i) and row["padding"] == payload
            assert row["id"] == "[REDACTED]"
            assert row["notes"].startswith("record <PII_") and "@" not in row["notes"]
            count += 1
        assert count == rows
    print(f"{rows} rows, {source.stat().st_size} source bytes, {peak} peak traced bytes")
    return peak


def main() -> None:
    detector = Policy(Masker(ner=False))
    detector.decisions("record 0@example.org", "input")
    with tempfile.TemporaryDirectory() as folder:
        small = measure(512, Path(folder), detector)
        large = measure(8192, Path(folder), detector)
        if large > small + 2 * 1024 * 1024:
            raise RuntimeError("Peak allocation growth exceeded 2 MiB")


if __name__ == "__main__":
    main()
