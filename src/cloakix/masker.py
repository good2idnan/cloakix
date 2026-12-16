"""The public entry point: ``Masker.mask(text)``."""

from __future__ import annotations

import importlib.util
import logging
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from itertools import islice
from types import MappingProxyType
from typing import TYPE_CHECKING

from cloakix.domains import DOMAINS
from cloakix.entities import ENTITIES, EntityInfo
from cloakix.languages import LANGUAGES
from cloakix.merge import PRIORITY, resolve
from cloakix.ner import multilingual
from cloakix.normalize import NormalizedText, fold, normalize
from cloakix.operators import Replacer
from cloakix.packs import DomainPack, LanguagePack, RecognizerPack
from cloakix.recognizers import common
from cloakix.recognizers.base import (
    AnalysisInput,
    ContextMatcher,
    Detection,
    PatternRecognizer,
    Recognizer,
)
from cloakix.recognizers.cities import CityRecognizer
from cloakix.recognizers.introductions import SubjectNameRecognizer
from cloakix.recognizers.known import KnownValuesRecognizer
from cloakix.recognizers.phone import PhoneRecognizer
from cloakix.regions import resolve_regions
from cloakix.segments import script_segments
from cloakix.types import Entity, MaskResult

if TYPE_CHECKING:
    from cloakix.ner.transformers_ner import TransformersNerRecognizer

logger = logging.getLogger("cloakix")

KnownValues = Mapping[str, Iterable[str]]


def _pick(registry: Mapping[str, object], codes: Iterable[str], kind: str) -> list[str]:
    picked = []
    for code in codes:
        code = code.lower()
        if code not in registry:
            raise ValueError(f"Unknown {kind} {code!r}. Available: {', '.join(sorted(registry))}")
        picked.append(code)
    return picked


class Masker:
    """Detect and mask personal identifiers in multilingual text.

    Example:
        >>> masker = Masker(ner=False)
        >>> masker.mask("جوالي 0551234567").text
        'جوالي <PHONE_1>'

    Args:
        languages: ar, en, ur (includes ur-Latn), ur-Latn, hi, fr, de or es.
        multilingual_ner: opt in to one shared model for the six experimental languages.
        regions: countries or groups (``"gcc"``, ``"sa"``, ``"ae"``, ``"qa"``, ``"kw"``,
            ``"bh"``, ``"om"``, ``"eg"``, experimental ``"pk"``).
        domains: industry packs (``"healthcare"``).
        ner: use the NER models for names and places. ``None`` (default) uses them when
            ``cloakix[ner]`` is installed; ``False`` runs rules only.
        entities: entity types to mask (default: all except ``ORGANIZATION``).
        keep: entity types to leave unmasked, e.g. ``["LOCATION", "DATE"]``.
        operator: default replacement: ``tag``, ``type``, ``redact``, ``mask`` or ``hash``.
        operators: per-type operator overrides, e.g. ``{"PHONE": "mask"}``.
        score_threshold: minimum confidence (0-1) for a detection to be masked.
        catch_all_numbers: also mask any other number with 6+ digits as ``ID_NUMBER``.
        hash_key: secret for the ``hash`` operator (or env var ``CLOAKIX_HASH_KEY``).
        device: torch device for NER models (``-1``/``"cpu"``, ``0``/``"cuda"``).
        custom_packs: trusted recognizers and entity types scoped to this instance.
    """

    def __init__(
        self,
        languages: Sequence[str] = ("ar", "en"),
        regions: Sequence[str] = ("gcc", "eg"),
        domains: Sequence[str] = ("healthcare",),
        *,
        ner: bool | None = None,
        multilingual_ner: bool = False,
        entities: Iterable[str] | None = None,
        keep: Iterable[str] = (),
        operator: str = "tag",
        operators: Mapping[str, str] | None = None,
        score_threshold: float = 0.5,
        catch_all_numbers: bool = True,
        hash_key: str | bytes | None = None,
        device: int | str | None = None,
        custom_packs: Sequence[RecognizerPack] = (),
    ) -> None:
        codes = dict.fromkeys(_pick(LANGUAGES, languages, "language"))
        if "ur" in codes:
            codes["ur-latn"] = None
        self.languages: list[LanguagePack] = [LANGUAGES[c] for c in codes]
        self.regions = resolve_regions(regions)
        self.language_codes = frozenset(lang.code for lang in self.languages)
        self.domains: list[DomainPack] = [DOMAINS[c] for c in _pick(DOMAINS, domains, "domain")]

        self._packs = tuple(custom_packs)
        self.entity_catalog, self._ranks = self._catalog()
        wanted = (
            {e.upper() for e in entities}
            if entities is not None
            else {name for name, info in self.entity_catalog.items() if info.masked_by_default}
        )
        kept = {k.upper() for k in keep}
        unknown = (wanted | kept) - set(self.entity_catalog)
        if unknown:
            raise ValueError(f"Unknown entity types: {', '.join(sorted(unknown))}")
        self.entities: frozenset[str] = frozenset(wanted - kept)

        key = hash_key if hash_key is not None else os.environ.get("CLOAKIX_HASH_KEY")
        self._hash_key = key.encode() if isinstance(key, str) else key
        self._operator = operator
        self._operators = {k.upper(): v for k, v in (operators or {}).items()}
        Replacer(operator, self._operators, self._hash_key)  # validate early

        self.score_threshold = score_threshold
        self._context_terms = self._collect_context_terms()
        self._context = ContextMatcher(self._context_terms)
        self._recognizers = self._build_recognizers(catch_all_numbers)
        self._custom = [r for pack in self._packs for r in pack.recognizers()]
        for r in self._custom:
            if not isinstance(r, Recognizer) or r.name == KnownValuesRecognizer.name:
                raise ValueError("Invalid custom recognizer")
            if isinstance(r, PatternRecognizer) and r.entity_type not in self.entity_catalog:
                raise ValueError("Unregistered custom entity type")
        self._ner = self._build_ner(ner, device, multilingual_ner)
        self.multilingual_ner = multilingual_ner
        self._route_rules = bool(
            self._custom
            or ("en" in self.language_codes and self.language_codes & {"ur-Latn", "fr", "de", "es"})
        )

    # -- construction -----------------------------------------------------------------------

    def _catalog(self) -> tuple[Mapping[str, EntityInfo], dict[str, int]]:
        catalog = dict(ENTITIES)
        order = list(PRIORITY)
        for pack in self._packs:
            for item in pack.entities:
                if item.name in catalog or not re.fullmatch("[A-Z][A-Z0-9_]*", item.name):
                    raise ValueError(f"Duplicate or invalid entity type: {item.name}")
                catalog[item.name] = item
                order.append(item.name)
            for name, target in pack.priority_before.items():
                if name not in {info.name for info in pack.entities} or target not in PRIORITY:
                    raise ValueError("Priorities must place a new type before a built-in type")
                order.remove(name)
                order.insert(order.index(target), name)
        return MappingProxyType(catalog), {name: i for i, name in enumerate(order)}

    def _collect_context_terms(self) -> dict[str, list[str]]:
        terms: dict[str, list[str]] = {}
        contexts = [lang.context for lang in self.languages]
        contexts.extend(pack.context for pack in self._packs)
        for context in contexts:
            for key, words in context.items():
                terms.setdefault(key, []).extend(words)
        lang_codes = {lang.code for lang in self.languages}
        for domain in self.domains:
            for lang_code, context in domain.context.items():
                if lang_code in lang_codes:
                    for key, words in context.items():
                        terms.setdefault(key, []).extend(words)
        return terms

    def _ner_ignore_words(self) -> set[str]:
        """Words a model detection may not consist of: the language packs' ignore lists plus
        every single-word context keyword ("Iqama", "MRN", "جوال" …), which label a value
        but are never personal data themselves."""
        words = {w for lang in self.languages for w in lang.ner_ignore}
        words |= {w for ws in self._context_terms.values() for w in ws if " " not in w.strip()}
        return words

    def _build_recognizers(self, catch_all_numbers: bool) -> list[Recognizer]:
        recognizers: list[Recognizer] = common.default_recognizers(catch_all_numbers)
        phone_rules = [rule for region in self.regions for rule in region.phone_rules]
        recognizers.append(PhoneRecognizer(phone_rules))
        cities = [city for region in self.regions for city in region.cities]
        if cities:
            recognizers.append(CityRecognizer(cities))
        for region in self.regions:
            recognizers.extend(region.recognizers())
        for domain in self.domains:
            recognizers.extend(domain.recognizers())
        for lang in self.languages:
            recognizers.extend(lang.recognizers())
        return recognizers

    def _build_ner(
        self, ner: bool | None, device: int | str | None, multilingual_ner: bool
    ) -> list[TransformersNerRecognizer]:
        shared_languages = self.language_codes & multilingual.LANGUAGES
        if multilingual_ner and (ner is False or not shared_languages):
            raise ValueError("multilingual_ner requires NER and a compatible language pack")
        if ner is False or not (multilingual_ner or any(lang.ner_model for lang in self.languages)):
            return []
        if importlib.util.find_spec("transformers") is None:
            if ner or multilingual_ner:
                from cloakix.ner.transformers_ner import INSTALL_HINT

                raise ImportError(INSTALL_HINT)
            logger.warning("NER disabled (%s). Using rules only.", "transformers not installed")
            return []
        from cloakix.ner.transformers_ner import TransformersNerRecognizer

        ignore = self._ner_ignore_words()
        models = [
            TransformersNerRecognizer(
                lang.ner_model,
                device=device,
                ignore=ignore,
                common_words=lang.ner_common_words,
                name_like_words=lang.ner_name_like_words,
                vocabulary=lang.ner_vocabulary,
                non_name_patterns=lang.ner_non_name_patterns,
                org_heads=lang.ner_org_heads,
                org_honorifics=lang.ner_org_honorifics,
                public_titles=lang.ner_public_titles,
                restore_case=lang.ner_restore_case,
            )
            for lang in self.languages
            if lang.ner_model is not None
        ]
        if multilingual_ner:
            models.append(
                TransformersNerRecognizer(
                    multilingual.MODEL,
                    device=device,
                    languages=shared_languages | {"mul"},
                    ignore=ignore | multilingual.TITLES,
                    common_words=multilingual.TITLES,
                )
            )
        return models

    # -- public API -------------------------------------------------------------------------

    @property
    def ner_enabled(self) -> bool:
        return bool(self._ner)

    def resolve_language_hint(self, hint: str | None) -> str | None:
        """Normalize a configured pack code, including the script tag in ur-Latn."""
        if hint is None:
            return None
        pack = LANGUAGES.get(hint.lower())
        if pack is None or pack.code not in self.language_codes:
            raise ValueError("language_hint must be an enabled language")
        return pack.code

    def load(self) -> Masker:
        """Load NER models now instead of on the first call (useful at server start)."""
        for recognizer in self._ner:
            recognizer.load()
        return self

    def analyze(
        self, text: str, *, known: KnownValues | None = None, language_hint: str | None = None
    ) -> list[Entity]:
        """Find identifiers without changing the text.

        Args:
            text: input text, possibly multilingual.
            language_hint: enabled language for ambiguous script runs.
            known: values you already know, e.g. ``{"PERSON": ["Ahmed Ali"], "MRN": ["778812"]}``.
                They are always masked wherever they appear.
        """
        language_hint = self.resolve_language_hint(language_hint)
        if not text:
            return []
        norm, data = self._prepare(text, language_hint)
        learned = [d for model in self._ner for d in model.analyze(data)]
        return self._resolve(norm, data, learned, known)

    def _prepare(
        self, text: str, language_hint: str | None
    ) -> tuple[NormalizedText, AnalysisInput]:
        norm = normalize(text)
        return norm, AnalysisInput(
            text=norm.text,
            folded=fold(norm.text),
            context=self._context,
            segments=script_segments(
                norm.text, self.language_codes, language_hint, shared_ner=self.multilingual_ner
            )
            if self._route_rules or self._ner
            else (),
        )

    def _resolve(
        self,
        norm: NormalizedText,
        data: AnalysisInput,
        learned: list[Detection],
        known: KnownValues | None = None,
    ) -> list[Entity]:
        projected = self._candidates(norm, data, learned, known)
        return [
            Entity(d.type, d.start, d.end, d.score, d.recognizer)
            for d in resolve(projected, norm.original, self._ranks)
        ]

    def _policy_candidates(self, text: str) -> list[Detection]:
        """All original-offset evidence, before SDK filters or overlap precedence."""
        norm, data = self._prepare(text, None)
        learned = [d for model in self._ner for d in model.analyze(data)]
        return self._candidates(norm, data, learned, None, policy=True)

    def _candidates(
        self,
        norm: NormalizedText,
        data: AnalysisInput,
        learned: list[Detection],
        known: KnownValues | None,
        *,
        policy: bool = False,
    ) -> list[Detection]:
        recognizers = list(self._recognizers)
        if known:
            recognizers.append(KnownValuesRecognizer(known))
        detections = [
            d
            for r in recognizers
            for d in r.analyze(data)
            if policy
            or (
                d.score >= self.score_threshold
                and (d.type in self.entities or d.recognizer == KnownValuesRecognizer.name)
            )
        ]
        # A shared model may classify the subject of a verb as a place. Only
        # prefer the grammar rule for identical spans that will still be masked.
        # Wider predictions and independent city recognizers retain their coverage.
        subjects = set()
        if any(d.type == "LOCATION" and d.recognizer == "ner_mul" for d in learned):
            rules = {r.name for r in recognizers if isinstance(r, SubjectNameRecognizer)}
            subjects = {(d.start, d.end) for d in detections if d.recognizer in rules}
        detections.extend(
            d
            for d in learned
            if policy
            or (
                d.score >= self.score_threshold
                and d.type in self.entities
                and not (
                    d.type == "LOCATION"
                    and d.recognizer == "ner_mul"
                    and (d.start, d.end) in subjects
                )
            )
        )
        for recognizer in self._custom:
            for d in recognizer.analyze(data):
                if (
                    d.type not in self.entity_catalog
                    or not 0 <= d.start < d.end <= len(norm.text)
                    or not 0 <= d.score <= 1
                ):
                    raise ValueError("Invalid custom detection")
                if policy or (d.type in self.entities and d.score >= self.score_threshold):
                    detections.append(d)
        # Different normalized spans can project onto one original character (e.g. ﬃ).
        return [
            Detection(d.type, *norm.to_original(d.start, d.end), d.score, d.recognizer)
            for d in detections
        ]

    def mask(
        self,
        text: str,
        *,
        known: KnownValues | None = None,
        operator: str | None = None,
        language_hint: str | None = None,
    ) -> MaskResult:
        """Return ``text`` with every detected identifier replaced.

        Args:
            text: input text (Arabic, English or mixed).
            known: values you already know (see :meth:`analyze`).
            language_hint: enabled language for ambiguous script runs.
            operator: override the default operator for this call.
        """
        entities = self.analyze(text, known=known, language_hint=language_hint)
        return self._render(text, entities, operator)

    def _render(self, text: str, entities: list[Entity], operator: str | None) -> MaskResult:
        replace = Replacer(operator or self._operator, self._operators, self._hash_key)
        parts: list[str] = []
        last = 0
        for e in entities:
            parts.append(text[last : e.start])
            parts.append(replace(e.type, text[e.start : e.end]))
            last = e.end
        parts.append(text[last:])
        return MaskResult(text="".join(parts), entities=entities)

    def mask_batch(
        self,
        texts: Iterable[str],
        *,
        operator: str | None = None,
        language_hint: str | None = None,
    ) -> list[MaskResult]:
        """Mask many texts. Tag numbers restart for every text."""
        language_hint = self.resolve_language_hint(language_hint)
        if not self._ner:
            return [self.mask(t, operator=operator, language_hint=language_hint) for t in texts]
        results = []
        iterator = iter(texts)
        while group := list(islice(iterator, 4)):
            prepared = [self._prepare(t, language_hint) for t in group]
            inputs = [data for _, data in prepared]
            detections: list[list[Detection]] = [[] for _ in group]
            for model in self._ner:
                for dest, found in zip(detections, model.analyze_batch(inputs), strict=True):
                    dest.extend(found)
            for (norm, data), learned in zip(prepared, detections, strict=True):
                entities = self._resolve(norm, data, learned) if norm.original else []
                results.append(self._render(norm.original, entities, operator))
        return results
