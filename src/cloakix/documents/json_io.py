"""Bounded JSON and streaming JSON Lines with exact field selectors."""

from __future__ import annotations

import json
import math
import re
from decimal import Decimal
from typing import IO, Any, TextIO

from cloakix.gateway._wire import _invalid_number, _unique_fields

from ._core import MAX_JSON, MAX_RECORD, DocumentError, Run
from .text import Lines

# Each candidate retains its original selector for whole-file validation.
Paths = dict[str, tuple[str, ...]]


def _steps(selector: str) -> tuple[str, ...]:
    if not selector.startswith("/") or re.search(r"~(?![01])", selector):
        raise DocumentError("invalid_json_pointer")
    steps = tuple(s.replace("~1", "/").replace("~0", "~") for s in selector[1:].split("/"))
    if len(steps) > 64:
        raise DocumentError("depth_limit")
    return steps


def _number(token: str) -> float:
    # Refuse silent rounding of unselected JSON numbers.
    value = float(token)
    if not math.isfinite(value) or Decimal(token) != Decimal(str(value)):
        raise DocumentError("number_precision")
    return value


def _visit(value: Any, paths: Paths, matched: set[str], run: Run, depth: int = 0) -> Any:
    if depth > 64:
        raise DocumentError("depth_limit")
    if run.actions and not paths:
        return value
    selected = [name for name, rest in paths.items() if not rest]
    if selected:
        if len(paths) != 1:
            raise DocumentError("ambiguous_selector")
        name = selected[0]
        matched.add(name)
        action = run.actions[name]
        if value is None:
            return None
        if isinstance(value, str):
            return run.apply(value, action)
        if action == "redact":
            # Remove the entire selected number, boolean or subtree.
            run.result.redacted_fields += 1
            run.result.replacements += 1
            return None
        raise DocumentError("scan_requires_text")
    if isinstance(value, str):
        return value if run.actions else run.apply(value)
    if isinstance(value, (dict, list)):
        array = isinstance(value, list)
        for key in range(len(value)) if array else value:
            children = {
                selector: rest[1:]
                for selector, rest in paths.items()
                if rest[0] == str(key) or (array and rest[0] == "*")
            }
            value[key] = _visit(value[key], children, matched, run, depth + 1)
    return value


def _formatted(text: str, result: Any) -> str:
    """Retain whitespace and numeric spelling in a scan of all string values."""
    values: list[str] = []

    def collect(node: Any) -> None:
        if isinstance(node, str):
            values.append(node)
        elif isinstance(node, (list, dict)):
            for child in node.values() if isinstance(node, dict) else node:
                collect(child)

    collect(result)
    decoder = json.JSONDecoder()
    parts: list[str] = []
    cursor = pos = index = 0
    # The source was already validated, including duplicate keys. Skip key tokens.
    colon = re.compile(r"\s*:")
    while (start := text.find('"', pos)) != -1:
        original, pos = decoder.raw_decode(text, start)
        if colon.match(text, pos):
            continue
        replacement = values[index]
        index += 1
        if replacement != original:
            parts.extend((text[cursor:start], json.dumps(replacement, ensure_ascii=False)))
            cursor = pos
    parts.append(text[cursor:])
    formatted = "".join(parts)
    if index != len(values) or json.loads(formatted) != result:
        raise DocumentError("output_mismatch")
    return formatted


def write_json(source: TextIO, target: IO[str], run: Run, *, lines: bool) -> None:
    paths = {name: _steps(name) for name in run.actions}
    matched: set[str] = set()
    preserve = run.preserve_formatting and not run.actions

    def record(text: str) -> None:
        run.check()
        if len(text) > MAX_JSON:
            raise DocumentError("document_limit")
        data = json.loads(
            text,
            object_pairs_hook=_unique_fields,
            parse_float=_number,
            parse_constant=_invalid_number,
        )
        result = _visit(data, paths, matched, run)
        if preserve:
            target.write(_formatted(text, result))
        else:
            json.dump(result, target, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        run.result.records += 1

    if lines:
        reader = Lines(source, run)
        for line in reader:
            record(line)
            if not preserve:
                target.write("\n")
            reader.remaining = MAX_RECORD
    else:
        record(source.read(MAX_JSON + 1))
    if paths.keys() - matched:
        raise DocumentError("missing_selector")
