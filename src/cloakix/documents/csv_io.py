"""Header-based UTF-8 CSV. Keep the original column order and cell values."""

from __future__ import annotations

import csv
from collections.abc import Iterator
from typing import IO, TextIO

from ._core import MAX_RECORD, Action, DocumentError, Run
from .text import Lines


def write_csv(source: TextIO, target: IO[str], run: Run) -> None:
    lines = Lines(source, run)
    record: list[str] = []

    def physical_lines() -> Iterator[str]:
        for line in lines:
            if run.preserve_formatting:
                record.append(line)
            yield line

    reader = csv.reader(physical_lines(), strict=True)
    writer = csv.writer(target)

    def emit(original: list[str], safe: list[str]) -> None:
        if not run.preserve_formatting:
            writer.writerow(safe)
            return
        raw = "".join(record)
        record.clear()
        # csv.reader has validated the row. Use the original quoting for each cell.
        offset = 0
        fields = []
        for old, new in zip(original, safe, strict=True):
            if raw.startswith('"', offset):
                offset += 2 + old.count('"')
                new = '"' + new.replace('"', '""') + '"'
            fields.append(new)
            offset += len(old) + 1
        ending = raw[len(raw.rstrip("\r\n")) :]
        target.write(",".join(fields) + ending)

    header = next(reader, [])
    if not header or any(not h.strip() for h in header) or len(set(header)) != len(header):
        raise DocumentError("invalid_header")
    if run.actions.keys() - set(header):
        raise DocumentError("missing_selector")
    default: Action = "keep" if run.actions else "scan"
    actions = [run.actions.get(h, default) for h in header]
    emit(header, header)
    lines.remaining = MAX_RECORD
    for row in reader:
        if row and len(row) != len(header):
            raise DocumentError("invalid_row")
        emit(row, [run.apply(value, actions[i]) for i, value in enumerate(row)])
        run.result.records += 1
        lines.remaining = MAX_RECORD
