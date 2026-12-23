"""Find values in the lines of a page, including values that wrap or sit in a table.

Detection works on text, but a page only has lines and cells, and no single way of joining
them suits every page. So they are read in several ways and a value found in any of them is
masked: down each column as running text, cell by cell, across each row, and with long words
joined again that were broken to fit a narrow cell.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import pairwise

from cloakix.gateway.policy import Decision
from cloakix.languages.en import FORM_WORDS
from cloakix.normalize import fold

from ._core import Edit, Run, splice
from .labels import can_be_name, heads_people, is_name_label, whole_name
from .pdf_text import Line

_BATCH = 30_000  # characters to scan at once
_APART = "\n•\n"  # no value continues across this
_LABELS = 6  # labels to try with one line
_NUMBER = re.compile(r"[\d.,%/-]{1,6}")
Part = tuple[Line, str]  # a line and the text that joins it to the next one
Piece = tuple[Line, int, int]


@dataclass(eq=False)
class Value:
    decision: Decision
    text: str
    pieces: list[Piece]  # where it is, line by line


def mask_rows(rows: list[list[Line]], run: Run) -> None:
    """Replace the values in every line. A value on two lines is replaced on both."""
    place = {line: n for n, line in enumerate(line for row in rows for line in row)}
    edits: dict[Line, list[Edit]] = {}
    seen = set()
    titles = {fold(word) for word in [*run.policy.masker._ner_ignore_words(), *FORM_WORDS]}
    values = _values(rows, run, titles)
    for value in values:
        if value.decision.primary == "PERSON":
            value.pieces = [p for p in value.pieces if not _is_label(p[0], titles)]
    values = [value for value in values if value.pieces]
    for value in sorted(
        values, key=lambda v: (place[v.pieces[0][0]], v.pieces[0][1], -len(v.text))
    ):
        key = (value.decision.primary, *value.pieces)
        if key in seen or all(_covered(p, edits.get(p[0], ())) for p in value.pieces):
            continue  # found in an earlier reading
        seen.add(key)
        label = run.label(value.decision, value.text)
        if label is not None:
            for line, start, end in value.pieces:
                edits.setdefault(line, []).append((start, end, label))
    for line, found in edits.items():
        merged: list[Edit] = []
        for start, end, label in sorted(found):
            if merged and start < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]), merged[-1][2])
            else:
                merged.append((start, end, label))
        for span, text in zip(
            line.spans, splice([s.text for s in line.spans], merged), strict=True
        ):
            span.text = text


def _covered(piece: Piece, edits: Iterable[Edit]) -> bool:
    return any(start <= piece[1] and piece[2] <= end for start, end, _ in edits)


def _is_label(line: Line, titles: set[str]) -> bool:
    """Is this "Patient name" or "Ward:", which is not a name?"""
    text = line.text.rstrip()
    named = text[-1:] in ":：" and _only_titles((line, 0, len(text)), titles)
    return named or is_name_label(text)


def _values(rows: list[list[Line]], run: Run, titles: set[str]) -> list[Value]:
    columns = _columns(rows)
    tables = [row for row in rows if len(row) > 1]
    found = _scan(run, ([(line, "")] for row in tables for line in row))
    # Down each column. A value that ends at a line end may continue below it.
    flowing = _scan(run, columns)
    ends = {v.pieces[-1][0]: v for v in flowing if _at_end(v.pieces[-1])}
    single: dict[Line, list[Value]] = {}
    for value in flowing + _scan(run, _broken_words(columns, ends)):
        # A name must not run on to the title of the next one, as in "Sara Ahmed" / "Dr. Ali".
        while len(value.pieces) > 1 and _only_titles(value.pieces[-1], titles):
            value.pieces.pop()
        if len(value.pieces) == 1:
            found.append(value)
            continue
        # Two phone numbers below each other can look like one long number.
        for line, _, _ in value.pieces:
            if line not in single:
                single[line] = _scan(run, [[(line, "")]])
        alone = [v for line, _, _ in value.pieces for v in single[line]]
        if all(
            _covered(
                p, [(s, e, "") for v in alone for _, s, e in v.pieces if v.pieces[0][0] is p[0]]
            )
            for p in value.pieces
        ):
            found += alone
        else:
            found.append(value)
    return [*found, *_across(tables, run, titles), *_labelled(rows, run, titles)]


def _only_titles(piece: Piece, titles: set[str]) -> bool:
    """Is this only a word such as "Phone" or "Dr", which is not a name?"""
    line, start, end = piece
    return all(fold(word) in titles for word in re.findall(r"\w+", line.text[start:end]))


def _scan(run: Run, groups: Iterable[list[Part]]) -> list[Value]:
    """Detect values in groups of lines. No value belongs to two groups."""
    values: list[Value] = []
    text = ""
    starts: list[int] = []
    lines: list[Line] = []

    def flush() -> None:
        for d in run.decide(text) if text.strip() else ():
            pieces = []
            for n in range(bisect_right(starts, d.start) - 1, len(starts)):
                if starts[n] >= d.end:
                    break
                start = max(d.start - starts[n], 0)
                end = min(d.end - starts[n], len(lines[n].text))
                if start < end:
                    pieces.append((lines[n], start, end))
            if pieces:
                values.append(Value(d, text[d.start : d.end], pieces))

    for group in groups:
        for line, join in group:
            starts.append(len(text))
            lines.append(line)
            text += line.text + join
        text += _APART
        if len(text) > _BATCH:
            flush()
            text = ""
            starts.clear()
            lines.clear()
    flush()
    return values


def _columns(rows: list[list[Line]]) -> list[list[Part]]:
    """Follow each line to the next one below it, in the same paragraph, column or cell."""
    columns: list[list[Line]] = []
    active: list[list[Line]] = []
    previous: list[Line] = []
    for row in rows:
        active = [c for c in active if row[0].y - c[-1].y <= 2.2 * max(c[-1].size, row[0].size)]
        # A picture can push the start of a paragraph beside the rest of it.
        beside = len(row) == len(previous) == 1
        pairs = sorted(
            (
                min(
                    abs(a.left - b.left),
                    abs(a.right - b.right),
                    abs(a.left + a.right - b.left - b.right) / 2,
                ),
                i,
                j,
            )
            for i, a in enumerate(c[-1] for c in active)
            for j, b in enumerate(row)
            if min(a.right, b.right) > max(a.left, b.left) or (beside and a is previous[0])
        )
        above: dict[int, int] = {}
        for _, i, j in pairs:
            if i not in above.values() and j not in above:
                above[j] = i
        # A line ends the other columns above it.
        ended = {i for _, i, _ in pairs} - set(above.values())
        started = []
        for j, line in enumerate(row):
            if j in above:
                active[above[j]].append(line)
            else:
                started.append([line])
        columns += started
        active = [c for i, c in enumerate(active) if i not in ended] + started
        previous = row
    cells = {line: len(row) for row in rows for line in row}
    return [_joined(column, cells) for column in columns]


def _joined(column: list[Line], cells: dict[Line, int]) -> list[Part]:
    left, right = min(a.left for a in column), max(a.right for a in column)
    width = max(a.right - a.left for a in column)
    parts = []
    for a, b in pairwise(column):
        need = b.first + 0.5 * a.size  # the first word below, with its space
        low, high = max(left, a.before + a.size), min(right, a.after - a.size)
        full = a.left - need < low if a.rtl else a.right + need > high
        wrapped = full or a.right - a.left + need > width or a.text[-1:] in ".:;,،؛"
        # Short numbers below each other are separate, unless the rest of the row is empty.
        numbers = _NUMBER.fullmatch(a.text) and _NUMBER.fullmatch(b.text)
        parts.append((a, " " if wrapped and not (numbers and cells[a] <= cells[b]) else "\n"))
    return [*parts, (column[-1], "")]


def _at_end(piece: Piece) -> bool:
    return not re.search(r"\w", piece[0].text[piece[2] :])


def _broken_words(columns: list[list[Part]], ends: dict[Line, Value]) -> Iterator[list[Part]]:
    """Join words that continue on the next line, such as a long email address."""
    for column in columns:
        right = max(line.right for line, _ in column)
        width = max(line.right - line.left for line, _ in column)
        breaks = [
            join == " " and a.right - a.left > 0.6 * width and _is_broken(a, b, ends.get(a), right)
            for (a, join), (b, _) in pairwise(column)
        ]
        n = 0
        while n < len(breaks):
            if not breaks[n]:
                n += 1
                continue
            first = n - 1 if n and column[n - 1][1] == " " else n  # keep a title in front of it
            group = [column[first]] if first < n else []
            while n < len(breaks) and breaks[n]:
                group.append((column[n][0], ""))
                n += 1
            yield [*group, (column[n][0], "")]


def _is_broken(a: Line, b: Line, value: Value | None, right: float) -> bool:
    last, first = a.text.split()[-1], b.text.split()[0]
    if last[-1] in "-/_@&=?#%+" or first[0] in "-/_@&=?#%+":
        return True
    if value and not re.search(r"@[^.]*$|://[^/]+/", value.text):
        return False  # a complete value, not the start of an address
    # Only a line without room for one more letter breaks inside a word.
    if re.search(r"@|://|www\.|\w\.\w", last + first):
        return a.rtl or a.right + 0.7 * a.size > min(right, a.after - a.size)
    return last[-1].isalpha() and first[0].isalpha() and a.right + 1.5 * a.size > a.after


def _across(rows: list[list[Line]], run: Run, titles: set[str]) -> Iterator[Value]:
    """Read a label with the cell beside it, such as "Patient name:" and "John Smith"."""
    groups = []
    for row in rows:
        parts = []
        for a, b in pairwise(row):
            label = len(row) == 2 or a.text[-1:] in ".:؛،"
            parts.append((a, " " if label or not _apart(a, b) else "\n"))
        if any(join == " " for _, join in parts):
            groups.append([*parts, (row[-1], "")])
    for value in _scan(run, groups):
        pieces = value.pieces[:1]
        for (a, _, _), piece in pairwise(value.pieces):
            if _apart(a, piece[0]):
                break
            pieces.append(piece)
        cut = len(pieces) < len(value.pieces)
        text = " ".join(line.text[start:end] for line, start, end in pieces)
        if cut and not re.search(r"[^\W\d]", text):
            continue  # numbers in separate cells are separate numbers
        if all(_only_titles(piece, titles) for piece in pieces):
            continue
        yield Value(value.decision, text if cut else value.text, pieces)


def _labelled(rows: list[list[Line]], run: Run, titles: set[str]) -> Iterator[Value]:
    """Read a label for a person with the lines beside it and below it."""
    groups: list[list[Part]] = []
    choices: list[list[Line]] = []
    below: set[Line] = set()
    tried: dict[Line, int] = {}

    def pair(label: Line, line: Line) -> None:
        tried[line] = tried.get(line, 0) + 1
        if tried[line] <= _LABELS and can_be_name(line.text):
            groups.append([(label, " " if label.text.rstrip()[-1:] in ":：" else ": "), (line, "")])

    for n, row in enumerate(rows):
        for label in row:
            if not is_name_label(label.text):
                continue
            # An English label has its value on the right, an Arabic one on the left.
            sides = [_beside(rows, n, label, left=left) for left in (label.rtl, not label.rtl)]
            choices.append([line for line in sides if line])
            under = _below(rows, n, label, titles)
            if len(row) > 1 and not heads_people(label.text, [line.text for line in row]):
                under = []
            below.update(under)
            for line in [*choices[-1], *under]:
                pair(label, line)
    names: dict[Line, list[Value]] = {}
    for value in _scan(run, groups):
        line, start, end = value.pieces[-1]
        if value.decision.primary == "PERSON" and not is_name_label(line.text):
            end = whole_name(line.text, end)
            found = Value(value.decision, line.text[start:end], [(line, start, end)])
            names.setdefault(line, []).append(found)
    chosen = {next((line for line in sides if line in names), None) for sides in choices}
    for line, values in names.items():
        if line in chosen or line in below:
            yield from values


def _beside(rows: list[list[Line]], n: int, label: Line, *, left: bool) -> Line | None:
    """Find the next cell on one side, also when it is centered beside a label of two lines."""

    def nearest(lines: list[Line]) -> Line | None:
        if left:
            lines = [line for line in lines if line.right <= label.left + 1]
            return max(lines, key=lambda line: line.right, default=None)
        lines = [line for line in lines if line.left >= label.right - 1]
        return min(lines, key=lambda line: line.left, default=None)

    around = [line for row in rows[max(0, n - 2) : n + 3] for line in row]
    close = [line for line in around if abs(line.y - label.y) < 1.3 * max(line.size, label.size)]
    same, other = nearest(rows[n]), nearest(close)
    if same is None or other is None:
        return other
    nearer = other.right - same.right if left else same.left - other.left
    return other if nearer > label.size else same


def _below(rows: list[list[Line]], n: int, label: Line, titles: set[str]) -> list[Line]:
    """List the lines under a label: one value, or a whole column of a table."""
    found: list[Line] = []
    last, step = label, 4.0 * label.size
    place = sum(line.left < label.left for line in rows[n])
    for row in rows[n + 1 :]:
        if len(row) == len(rows[n]) > 1:  # the same columns, where text can keep to either side
            under = [sorted(row, key=lambda line: line.left)[place]]
        else:
            under = [a for a in row if min(a.right, label.right) > max(a.left, label.left)]
        if row[0].y - last.y > step or (len(rows[n]) > 1 and len(row) == 1 and not found):
            break
        if not under:
            continue
        words = fold(under[0].text).split()
        if is_name_label(under[0].text) or all(word.strip(".:") in titles for word in words):
            break
        if len(rows[n]) == 1 and found:
            break
        found += under
        last, step = under[0], max(step, 1.6 * (under[0].y - last.y))
    return found


def _apart(a: Line, b: Line) -> bool:
    """Are two neighbours in a row clearly in separate cells?"""
    return max(a.left, b.left) - min(a.right, b.right) > 1.25 * max(a.size, b.size)
