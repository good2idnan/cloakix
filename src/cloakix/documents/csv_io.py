"""Header-based UTF-8 CSV. Keep the original column order and cell values."""

from __future__ import annotations

import csv
from typing import IO, TextIO

from ._core import MAX_RECORD, Action, DocumentError, Run
from .text import Lines


def write_csv(source: TextIO, target: IO[str], run: Run) -> None:
    lines = Lines(source, run)
    reader = csv.reader(lines, strict=True)
    writer = csv.writer(target)
    header = next(reader, [])
    if not header or any(not h.strip() for h in header) or len(set(header)) != len(header):
        raise DocumentError("invalid_header")
    if run.actions.keys() - set(header):
        raise DocumentError("missing_selector")
    default: Action = "keep" if run.actions else "scan"
    actions = [run.actions.get(h, default) for h in header]
    writer.writerow(header)
    lines.remaining = MAX_RECORD
    for row in reader:
        if row and len(row) != len(header):
            raise DocumentError("invalid_row")
        writer.writerow([run.apply(value, actions[i]) for i, value in enumerate(row)])
        run.result.records += 1
        lines.remaining = MAX_RECORD
