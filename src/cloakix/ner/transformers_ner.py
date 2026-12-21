"""NER recognizer backed by a Hugging Face token-classification model.

Requires the optional extra: ``pip install "cloakix[ner]"``.
The model is downloaded from the Hugging Face Hub on first use and cached locally
(``~/.cache/huggingface``). Set ``HF_HUB_OFFLINE=1`` to run fully offline after that.
"""

from __future__ import annotations

import os
import re
import sys
import threading
import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from itertools import islice
from pathlib import Path
from typing import Any
from weakref import WeakValueDictionary

from cloakix.ner.multilingual import LABEL_PREFIXES
from cloakix.ner.spec import NerModelSpec
from cloakix.normalize import fold, fold_keep_maqsura
from cloakix.recognizers.base import AnalysisInput, Detection, Recognizer
from cloakix.recognizers.names import (
    AR_NAME_CONNECTORS,
    EN_NAME_CONNECTORS,
    arabic_prefix_variants,
)

INSTALL_HINT = 'NER requires Python 3.11+ and the model packages. Run pip install "cloakix[ner]"'

_WORD = re.compile(
    r"(?:[^\W_]|[\u0300-\u036f\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962-\u0963])+"
)
_CONNECTORS = AR_NAME_CONNECTORS | EN_NAME_CONNECTORS
# A short lower-case Latin run ("lina saleh") inside text in another script.
_LOWER_RUN = re.compile(r"[a-z]+(?:[ '-][a-z]+){0,3}")
_OTHER_SCRIPT = re.compile("[\u0590-\u08ff\u0900-\u0dff]")
_CAPITAL = re.compile(r"\b[a-z]")


def _ending(words: Iterable[str], repeat: Iterable[str] = ()) -> re.Pattern[str] | None:
    """Folded ``words`` (with Arabic prefixes), then any ``repeat`` words, at the end."""
    alts = sorted(
        {v for w in words for v in arabic_prefix_variants(fold(w))}, key=len, reverse=True
    )
    if not alts:
        return None
    more = sorted({fold(w) for w in repeat}, key=len, reverse=True)
    tail = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in more) or "(?!)"
    head = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in alts)
    return re.compile(rf"(?<!\w)(?:{head})(?:\s+(?:{tail}))*\s*$")


_LOAD_LOCK = threading.Lock()
_BATCH_SIZE = 4
_STRIDE = 32


class _SharedPipeline:
    """Keep the tokenizer lock and model alive for as long as any user needs them."""

    def __init__(self, pipe: Any) -> None:
        self.pipe = pipe
        self.lock = threading.Lock()


_CACHE: WeakValueDictionary[tuple[str, str, int | str], _SharedPipeline] = WeakValueDictionary()


def _chunks(text: str, max_chars: int) -> Iterator[tuple[int, str]]:
    """Bound tokenizer input memory. Each piece also gets overlapping token windows."""
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            cut = text.rfind(" ", start + max_chars // 2, end)
            if cut > start:
                end = cut
        yield start, text[start:end]
        if end == len(text):
            return
        overlap = min(128, max_chars // 4)
        start = max(start + 1, end - overlap)
        boundary = text.find(" ", start, min(start + overlap // 2, end))
        if boundary >= 0:
            start = boundary + 1


def _expand_to_word(text: str, start: int, end: int) -> tuple[int, int]:
    while start > 0 and (
        text[start - 1].isalnum() or unicodedata.category(text[start - 1]).startswith("M")
    ):
        start -= 1
    while end < len(text) and (
        text[end].isalnum() or unicodedata.category(text[end]).startswith("M")
    ):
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
        max_chars: int = 4096,
        ignore: Iterable[str] = (),
        common_words: Iterable[str] = (),
        name_like_words: Iterable[str] = (),
        vocabulary: Iterable[str] = (),
        non_name_patterns: Iterable[str] = (),
        vocabulary_min_score: float = 0.9,
        lone_word_min_score: float = 0.8,
        languages: Iterable[str] | None = None,
        org_heads: Iterable[str] = (),
        org_honorifics: Iterable[str] = (),
        public_titles: Iterable[str] = (),
        restore_case: bool = False,
        restored_min_score: float = 0.9,
        restored_max_score: float = 0.75,
    ) -> None:
        self.spec = spec
        self.languages = frozenset(languages if languages is not None else (spec.language,))
        self.name = f"ner_{spec.language}"
        if max_chars < 1:
            raise ValueError("max_chars must be positive")
        self.device = -1 if device is None or device == "cpu" else device
        self.max_chars = max_chars
        self.ignore = frozenset(fold(w).strip() for w in ignore if w.strip())
        self.common_words = frozenset(fold_keep_maqsura(w) for w in common_words)
        self.name_like_words = frozenset(fold_keep_maqsura(w) for w in name_like_words)
        self.vocabulary = frozenset(vocabulary)
        patterns = [p for p in non_name_patterns if p]
        self._non_name = re.compile("|".join(f"(?:{p})" for p in patterns)) if patterns else None
        self.vocabulary_min_score = vocabulary_min_score
        self.lone_word_min_score = lone_word_min_score
        public_titles = list(public_titles)
        self._org_re = _ending(org_heads, org_honorifics)
        self._public_re = _ending(public_titles, public_titles)
        self._public_words = frozenset(fold(t) for t in public_titles if " " not in t)
        self.restore_case = restore_case
        self.restored_min_score = restored_min_score
        self.restored_max_score = restored_max_score
        self._shared: _SharedPipeline | None = None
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

    def _retype(self, folded: str, start: int, end: int) -> tuple[str, int, int] | None:
        """A person span inside an organization name ("مستشفى الشيخ خليفة بن زايد") becomes
        ``ORGANIZATION``; one after a royal title ("ولي العهد الأمير …"), ``PUBLIC_FIGURE``."""
        inner = start  # skip royal titles the model put in the span: "الأمير محمد بن سلمان"
        for word in _WORD.finditer(folded, start, end):
            if word.group() not in self._public_words:
                inner = word.start()
                break
        else:
            return None
        window = max(0, start - 80)
        org = self._org_re.search(folded, window, start) if self._org_re is not None else None
        if org:
            return "ORGANIZATION", org.start(), end
        if inner > start or (
            self._public_re is not None and self._public_re.search(folded, window, start)
        ):
            return "PUBLIC_FIGURE", inner, end
        return None

    def _restored(self, text: str, chunk: str) -> str | None:
        """``chunk`` with capital letters when it is a short lower-case run in other text."""
        if self.restore_case and _LOWER_RUN.fullmatch(chunk.strip()) and _OTHER_SCRIPT.search(text):
            return _CAPITAL.sub(lambda m: m.group().upper(), chunk)
        return None

    def _accept_restored(self, text: str, start: int, end: int, score: float) -> bool:
        """A name found only after adding capitals must be sure and not a dictionary word."""
        return score >= self.restored_min_score and not any(
            w.lower() in self.vocabulary or self._common(w) for w in _WORD.findall(text[start:end])
        )

    def cached_directory(self) -> Path | None:
        """Look up the pinned snapshot without contacting the Hub."""
        from huggingface_hub import try_to_load_from_cache

        config = try_to_load_from_cache(
            self.spec.model_id, "config.json", revision=self.spec.revision
        )
        if not isinstance(config, str):
            return None
        directory = Path(config).parent
        if (directory / "vocab.txt").is_file() and any(
            (directory / name).is_file() for name in ("model.safetensors", "pytorch_model.bin")
        ):
            return directory
        return None

    def load(self, *, local_only: bool = False) -> None:
        """Download (if needed) and load the model. Called lazily on first use."""
        if self._pipe is not None:
            return
        key = (self.spec.model_id, self.spec.revision, self.device)
        with _LOAD_LOCK:
            shared = _CACHE.get(key)
            if shared is None:
                if local_only:
                    directory = self.cached_directory()
                    if directory is None:
                        raise OSError("Missing local checkpoint")
                    shared = _SharedPipeline(self._create_pipeline(directory))
                else:
                    shared = _SharedPipeline(self._create_pipeline())
                _CACHE[key] = shared
            self._shared = shared
            self._lock = shared.lock
            self._pipe = shared.pipe

    def _create_pipeline(self, directory: Path | None = None) -> Any:
        if sys.version_info < (3, 11):
            raise ImportError(INSTALL_HINT)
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
            pipe = pipeline(
                "token-classification",
                model=str(directory) if directory else self.spec.model_id,
                revision=None if directory else self.spec.revision,
                aggregation_strategy="simple",
                device=self.device,
                stride=_STRIDE,
                use_fast=True,
            )
            # Some pinned tokenizers use an effectively infinite default length.
            if pipe.tokenizer is None:
                raise RuntimeError("The NER pipeline requires a fast tokenizer")
            pipe.tokenizer.model_max_length = min(
                pipe.tokenizer.model_max_length, pipe.model.config.max_position_embeddings
            )
            return pipe
        finally:
            hf_logging.set_verbosity(verbosity)
            if progress:
                hf_logging.enable_progress_bar()
            if conversion is None:
                os.environ.pop("DISABLE_SAFETENSORS_CONVERSION", None)
            else:
                os.environ["DISABLE_SAFETENSORS_CONVERSION"] = conversion

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        return self.analyze_batch([data])[0]

    def analyze_batch(self, inputs: Sequence[AnalysisInput]) -> list[list[Detection]]:
        """Group at most four same-model runs without concatenating documents."""
        out: list[list[Detection]] = [[] for _ in inputs]
        windows = (
            (i, start + offset, restored or chunk, lang, restored is not None)
            for i, data in enumerate(inputs)
            for start, end, lang in data.segments
            if lang in self.languages
            for offset, chunk in _chunks(data.text[start:end], self.max_chars)
            for restored in (self._restored(data.text, chunk),)
        )
        while batch := list(islice(windows, _BATCH_SIZE)):
            self.load()
            chunks = [chunk for _, _, chunk, _, _ in batch]
            with self._lock:
                if len(chunks) == 1:
                    results = [self._pipe(chunks[0])]
                else:
                    results = self._pipe(chunks, batch_size=_BATCH_SIZE, num_workers=0)
            for (index, base, chunk, lang, restored), predictions in zip(
                batch, results, strict=True
            ):
                text = inputs[index].text
                prefix = LABEL_PREFIXES.get(lang)
                # A model may split a multiword label into several predictions.
                # Only trim tokens in a confirmed phrase, never the value after it.
                label_ends = (
                    {
                        pos: match.end()
                        for match in prefix.finditer(chunk)
                        for pos in range(match.start(), match.end())
                    }
                    if prefix
                    else {}
                )
                for p in predictions:
                    entity_type = self.spec.label_map.get(str(p["entity_group"]))
                    if entity_type is None or p["start"] is None or p["end"] is None:
                        continue
                    # Never expand across a script switch or document boundary.
                    left, right = p["start"], p["end"]
                    while left < right and chunk[left].isspace():
                        left += 1
                    while right > left and chunk[right - 1].isspace():
                        right -= 1
                    if left >= right:
                        continue
                    left, right = _expand_to_word(chunk, left, right)
                    left = label_ends.get(left, left)
                    while left < right and chunk[left].isspace():
                        left += 1
                    if left >= right:
                        continue
                    span = self._refine(text, entity_type, base + left, base + right)
                    if span is None:
                        continue
                    score = float(p["score"])
                    if entity_type == "PERSON" and self._drop_single_word(text, *span, score):
                        continue
                    if restored:
                        if entity_type != "PERSON" or not self._accept_restored(text, *span, score):
                            continue
                        score = min(score, self.restored_max_score)
                    start, end = span
                    if entity_type == "PERSON":
                        changed = self._retype(inputs[index].folded, start, end)
                        if changed:
                            entity_type, start, end = changed
                    out[index].append(Detection(entity_type, start, end, score, self.name))
        return out
