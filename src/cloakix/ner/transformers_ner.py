"""NER recognizer backed by a Hugging Face token-classification model.

Requires the optional extra: ``pip install "cloakix[ner]"``.
The model is downloaded from the Hugging Face Hub on first use and cached locally
(``~/.cache/huggingface``). Set ``HF_HUB_OFFLINE=1`` to run fully offline after that.
"""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Iterable
from typing import Any

from cloakix.ner.spec import NerModelSpec
from cloakix.normalize import fold, fold_keep_maqsura
from cloakix.recognizers.base import AnalysisInput, Detection, Recognizer
from cloakix.recognizers.names import AR_NAME_CONNECTORS, EN_NAME_CONNECTORS

INSTALL_HINT = 'NER models need extra packages: pip install "cloakix[ner]"'

_WORD = re.compile(r"[^\W_]+")  # letters and digits; splits "didn't" and "Al-Qahtani"
_CONNECTORS = AR_NAME_CONNECTORS | EN_NAME_CONNECTORS


def _chunks(text: str, max_chars: int) -> list[tuple[int, str]]:
    """Split text at whitespace into pieces of at most ``max_chars`` (with offsets)."""
    pieces = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            cut = text.rfind(" ", start, end)
            if cut > start:
                end = cut
        pieces.append((start, text[start:end]))
        start = end
    return pieces


def _expand_to_word(text: str, start: int, end: int) -> tuple[int, int]:
    while start > 0 and text[start - 1].isalnum():
        start -= 1
    while end < len(text) and text[end].isalnum():
        end += 1
    return start, end


class TransformersNerRecognizer(Recognizer):
    """Names, places and organizations from a token-classification model.

    ``ignore`` lists words (any case/spelling variant) that the model sometimes mislabels,
    such as "ER", "Iqama" or "الملك". ``common_words`` are everyday words that are never names
    ("because", "didn", "Allah", "ممتاز"); ``name_like_words`` count as common words only in
    lower case ("said", not "Said"). A detection made only of ignored words, common words and
    single characters is dropped, and common words are trimmed from both ends of a person
    span: "Im Ahmed" -> "Ahmed", "علي ممتاز" -> "علي". A word right after a connector stays
    ("عبد الله", "Abd Allah"). Common words are matched without folding "ى" into "ي", so the
    preposition "على" is trimmed but the name "علي" is not.

    ``non_name_patterns`` (regular expressions for whole words, e.g. greeting spellings such as
    "assalamualaikum") count as common words. ``vocabulary`` is a dictionary of everyday words:
    a one-word person detection of such a word is dropped when written in lower case or when
    the score is below ``vocabulary_min_score`` ("missed", "Missed"). A comment that is only one
    word is not masked as a person when the score is below ``lone_word_min_score`` ("Vgood"),
    while a confident one-word name ("Ahmed") still is.
    """

    def __init__(
        self,
        spec: NerModelSpec,
        device: int | str | None = None,
        max_chars: int = 1000,
        ignore: Iterable[str] = (),
        common_words: Iterable[str] = (),
        name_like_words: Iterable[str] = (),
        vocabulary: Iterable[str] = (),
        non_name_patterns: Iterable[str] = (),
        vocabulary_min_score: float = 0.9,
        lone_word_min_score: float = 0.8,
    ) -> None:
        self.spec = spec
        self.name = f"ner_{spec.language}"
        self.device = -1 if device is None else device
        self.max_chars = max_chars
        self.ignore = frozenset(fold(w).strip() for w in ignore if w.strip())
        self.common_words = frozenset(fold_keep_maqsura(w) for w in common_words)
        self.name_like_words = frozenset(fold_keep_maqsura(w) for w in name_like_words)
        self.vocabulary = frozenset(vocabulary)
        patterns = [p for p in non_name_patterns if p]
        self._non_name = re.compile("|".join(f"(?:{p})" for p in patterns)) if patterns else None
        self.vocabulary_min_score = vocabulary_min_score
        self.lone_word_min_score = lone_word_min_score
        self._pipe: Any = None
        self._lock = threading.Lock()

    def _common(self, word: str) -> bool:
        key = fold_keep_maqsura(word)
        if key in self.common_words or (key in self.name_like_words and word.islower()):
            return True
        return self._non_name is not None and bool(self._non_name.fullmatch(word.lower()))

    def _drop_single_word(self, text: str, start: int, end: int, score: float) -> bool:
        """A one-word person detection that is an everyday word, or an unsure lone word."""
        word = text[start:end]
        if not _WORD.fullmatch(word):
            return False
        if word.lower() in self.vocabulary and (
            word.islower() or score < self.vocabulary_min_score
        ):
            return True
        only_word = _WORD.findall(text) == [word]
        return only_word and score < self.lone_word_min_score

    def _not_a_name(self, word: str) -> bool:
        return len(word) < 2 or fold(word) in self.ignore or self._common(word)

    def _refine(self, text: str, entity_type: str, start: int, end: int) -> tuple[int, int] | None:
        """Drop a detection without a name-like word; trim common words off a person span."""
        words = [(start + m.start(), start + m.end()) for m in _WORD.finditer(text[start:end])]
        if all(self._not_a_name(text[s:e]) for s, e in words):
            return None
        if entity_type != "PERSON":
            return start, end
        first, last = 0, len(words) - 1
        while self._common(text[slice(*words[first])]):
            first += 1
        while self._common(text[slice(*words[last])]) and (
            fold(text[slice(*words[last - 1])]) not in _CONNECTORS
        ):
            last -= 1
        return words[first][0], words[last][1]

    def load(self) -> None:
        """Download (if needed) and load the model. Called lazily on first use."""
        if self._pipe is not None:
            return
        try:
            from transformers import pipeline
            from transformers.utils import logging as hf_logging
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise ImportError(INSTALL_HINT) from exc
        # The NER checkpoints ship an unused pooler layer; hide the harmless load report
        # and the weight-loading progress bars, then restore the caller's settings.
        verbosity = hf_logging.get_verbosity()
        progress = hf_logging.is_progress_bar_enabled()
        hf_logging.set_verbosity_error()
        hf_logging.disable_progress_bar()
        # When a pinned revision only has .bin weights, transformers starts a background
        # download of a safetensors copy from an unmerged Hub pull request (conversion bot).
        # That copy is never used for the pinned revision; switch the download off.
        conversion = os.environ.get("DISABLE_SAFETENSORS_CONVERSION")
        os.environ["DISABLE_SAFETENSORS_CONVERSION"] = "1"
        try:
            self._pipe = pipeline(
                "token-classification",
                model=self.spec.model_id,
                revision=self.spec.revision,
                aggregation_strategy="simple",
                device=self.device,
            )
        finally:
            hf_logging.set_verbosity(verbosity)
            if progress:
                hf_logging.enable_progress_bar()
            if conversion is None:
                os.environ.pop("DISABLE_SAFETENSORS_CONVERSION", None)
            else:
                os.environ["DISABLE_SAFETENSORS_CONVERSION"] = conversion

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        segments = [s for s in data.segments if s[2] == self.spec.language]
        if not segments:
            return []
        self.load()
        out = []
        for seg_start, seg_end, _ in segments:
            for offset, chunk in _chunks(data.text[seg_start:seg_end], self.max_chars):
                with self._lock:  # tokenizers are not safe for concurrent calls
                    predictions = self._pipe(chunk)
                base = seg_start + offset
                for p in predictions:
                    entity_type = self.spec.label_map.get(str(p["entity_group"]))
                    if entity_type is None or p["start"] is None:
                        continue
                    start, end = _expand_to_word(data.text, base + p["start"], base + p["end"])
                    span = self._refine(data.text, entity_type, start, end)
                    if span is None:
                        continue
                    score = float(p["score"])
                    if entity_type == "PERSON" and self._drop_single_word(data.text, *span, score):
                        continue
                    out.append(Detection(entity_type, *span, score, self.name))
        return out
