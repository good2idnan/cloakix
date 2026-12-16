"""Combine detections from all recognizers into one non-overlapping list."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from cloakix.recognizers.base import Detection

# When two different types overlap with the same score, the earlier type wins.
PRIORITY: list[str] = [
    "CREDIT_CARD",
    "IBAN",
    "NATIONAL_ID",
    "EMAIL",
    "URL",
    "IP_ADDRESS",
    "PHONE",
    "PASSPORT",
    "MRN",
    "INSURANCE_NUMBER",
    "REFERENCE_NUMBER",
    "BANK_ACCOUNT",
    "DATE",
    "ADDRESS",
    "SOCIAL_HANDLE",
    "PERSON",
    "PUBLIC_FIGURE",
    "LOCATION",
    "ORGANIZATION",
    "ID_NUMBER",
]
_RANK = {name: i for i, name in enumerate(PRIORITY)}

# Word-like types whose neighbouring pieces ("خالد" + "الحربي") form one entity.
_JOIN_ACROSS_SPACES = frozenset(["PERSON", "PUBLIC_FIGURE", "LOCATION", "ORGANIZATION", "ADDRESS"])


def _merge_same_type(detections: list[Detection], text: str) -> list[Detection]:
    merged: list[Detection] = []
    for d in sorted(detections, key=lambda d: (d.type, d.start, -d.end)):
        if merged and merged[-1].type == d.type:
            last = merged[-1]
            gap = text[last.end : d.start] if d.start > last.end else ""
            touching = (
                (d.type == "PERSON" and gap in {"-", "‐", "‑", "’", "'"})
                or (d.type in _JOIN_ACROSS_SPACES and len(gap) <= 2 and not gap.strip())
                or d.start <= last.end
            )
            if touching:
                best = last if last.score >= d.score else d
                merged[-1] = Detection(
                    d.type,
                    last.start,
                    max(last.end, d.end),
                    max(last.score, d.score),
                    best.recognizer,
                )
                continue
        merged.append(d)
    return merged


def _cover(group: list[Detection], end: int, ranks: Mapping[str, int]) -> Detection:
    if len(group) == 1:
        return group[0]
    start = group[0].start
    # Prefer a detector that recognized the whole identifier, e.g. an email containing
    # a known first name. Keep the usual score and type precedence for identical spans.
    best = min(
        group,
        key=lambda d: (
            (d.start, d.end) != (start, end),
            -d.score,
            ranks.get(d.type, len(ranks)),
            -(d.end - d.start),
            d.start,
        ),
    )
    return Detection(best.type, start, end, best.score, best.recognizer)


def resolve(
    detections: Iterable[Detection], text: str, ranks: Mapping[str, int] = _RANK
) -> list[Detection]:
    """Cover every detected character and return non-overlapping spans in reading order."""
    candidates = sorted(_merge_same_type(list(detections), text), key=lambda d: d.start)
    resolved: list[Detection] = []
    group: list[Detection] = []
    end = 0
    for d in candidates:
        if group and d.start >= end:
            resolved.append(_cover(group, end, ranks))
            group = []
        group.append(d)
        end = max(end, d.end)
    if group:
        resolved.append(_cover(group, end, ranks))
    return resolved
