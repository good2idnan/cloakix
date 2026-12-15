"""Read complete physical lines and bound multiline CSV records."""

from __future__ import annotations

from typing import IO, TextIO

from ._core import MAX_RECORD, DocumentError, Run


class Lines:
    def __init__(self, source: TextIO, run: Run) -> None:
        self.source = source
        self.run = run
        self.remaining = MAX_RECORD

    def __iter__(self) -> Lines:
        return self

    def __next__(self) -> str:
        self.run.check()
        line = self.source.readline(self.remaining + 1)
        if not line:
            raise StopIteration
        self.remaining -= len(line)
        if self.remaining < 0:
            raise DocumentError("record_limit")
        if "\x00" in line:
            raise DocumentError("invalid_text")
        return line


def write_text(source: TextIO, target: IO[str], run: Run) -> None:
    if run.actions:
        raise DocumentError("selectors_not_supported")
    lines = Lines(source, run)
    for line in lines:
        text = line.rstrip("\r\n")
        target.write(run.apply(text) + line[len(text) :])
        run.result.records += 1
        lines.remaining = MAX_RECORD
