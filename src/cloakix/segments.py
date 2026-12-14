"""Route same-script phrases to compatible language packs, preserving offsets."""

from __future__ import annotations

import re
from collections.abc import Iterable

from cloakix.routing import language, word_runs

_WORD = re.compile(r"\S+")
_BREAK = re.compile(r"[,،;؛.!?؟۔:\n]")
_MAX_GAP = 64
MAX_WORD_LENGTH = 64
Segment = tuple[int, int, str]


def script_segments(
    text: str,
    languages: Iterable[str] = ("ar", "en"),
    hint: str | None = None,
    *,
    shared_ner: bool = False,
) -> tuple[Segment, ...]:
    """Return half-open routing spans. Numbers alone and very long tokens stay rules-only."""
    enabled = frozenset(languages)
    if hint is not None and hint not in enabled:
        raise ValueError("language_hint must be an enabled language")
    runs: list[Segment] = []
    shared = bool(enabled & {"ur", "ur-Latn", "fr", "de", "es"})
    broken = False
    for match in _WORD.finditer(text):
        word = match.group()
        if len(word) > MAX_WORD_LENGTH:
            broken = True
            continue
        for start, end, family in word_runs(word, match.start()):
            if runs and not broken and runs[-1][2] == family:
                prior, stop, _ = runs[-1]
                if not shared or (
                    start - stop < _MAX_GAP and not _BREAK.search(text, stop - 1, start)
                ):
                    runs[-1] = (prior, end, family)
                    continue
            runs.append((start, end, family))
            broken = False

    result: list[Segment] = []
    for start, end, family in runs:
        part = text[start:end]
        route = language(part, family, enabled, None if family == "arabic" else hint)
        if family == "arabic" and route == "und" and {"ar", "ur"} & enabled:
            # A change of evidence can also occur without punctuation. Ambiguous
            # names inherit the preceding cue, never a cue in another phrase.
            fallback = "mul" if shared_ner and "ur" in enabled else "und"
            current = hint if hint in ("ar", "ur") else fallback
            candidates = frozenset(("ar", "ur"))
            for token in _WORD.finditer(text, start, end):
                choice = language(token.group(), family, candidates, None)
                if choice != "und" and choice != current:
                    if token.start() > start:
                        stop = token.start()
                        while stop > start and text[stop - 1].isspace():
                            stop -= 1
                        result.append((start, stop, current if current in enabled else fallback))
                    current = choice
                    start = token.start()
            route = current if current in enabled else fallback
        result.append((start, end, route))
    return tuple(result)
