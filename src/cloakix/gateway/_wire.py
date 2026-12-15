"""Strict UTF-8 JSON shared by the two HTTP boundaries."""

import json
from typing import Any, NoReturn


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON fields")
    return result


def _invalid_number(_: str) -> NoReturn:
    raise ValueError("Invalid JSON number")


def parse_object(raw: bytearray) -> dict[str, Any]:
    data = json.loads(
        raw.decode("utf-8"), object_pairs_hook=_unique_fields, parse_constant=_invalid_number
    )
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    return data
