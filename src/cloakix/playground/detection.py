"""Shared local model selection and per-request masking for both playground tabs."""

from __future__ import annotations

import sys
from collections import Counter
from importlib.util import find_spec
from threading import Event, Lock
from typing import Literal

from pydantic import Field, field_validator

from cloakix import Masker
from cloakix.api.gateway import Strict
from cloakix.documents import FilePolicy
from cloakix.documents._core import Run
from cloakix.entities import ENTITIES
from cloakix.gateway import GatewayError, Policy
from cloakix.ner import multilingual
from cloakix.operators import Replacer

PACKS = ("en", "ar", "ur", "hi", "fr", "de", "es")
PROFILES = {"auto": PACKS, "ar-en": ("ar", "en"), **{code: (code,) for code in (*PACKS, "ur-Latn")}}
MODELS = {"en": "English BERT", "ar": "CAMeLBERT", "mul": "Multilingual DistilBERT"}


class Settings(Strict):
    mode: Literal["hybrid", "rules"] = "rules"
    language: str = "auto"
    operator: Literal["redact", "type", "tag"] = "redact"
    categories: list[str] = Field(
        default_factory=lambda: list(ENTITIES), min_length=1, max_length=len(ENTITIES)
    )

    @field_validator("language")
    @classmethod
    def language_known(cls, value: str) -> str:
        if value not in PROFILES:
            raise ValueError("Unknown language")
        return value

    @field_validator("categories")
    @classmethod
    def categories_known(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values) or not set(values) <= ENTITIES.keys():
            raise ValueError("Invalid categories")
        return values


def _masker(language: str, hybrid: bool) -> Masker:
    codes = PROFILES[language]
    return Masker(
        languages=codes,
        regions=["gcc", "eg", "pk"],
        ner=hybrid,
        multilingual_ner=hybrid and bool(multilingual.LANGUAGES.intersection(codes)),
    )


class Engine:
    """Share loaded pipelines but never share values, tag numbering or counters."""

    def __init__(self) -> None:
        self.policies: dict[tuple[str, str], Policy] = {}
        self.lock = Lock()
        self.states = dict.fromkeys(MODELS, "missing")
        if sys.version_info >= (3, 11) and find_spec("transformers") and find_spec("torch"):
            try:
                for model in _masker("auto", True)._ner:
                    if model.cached_directory():
                        self.states[model.spec.language] = "cached"
            except (ImportError, OSError, ValueError):
                pass

    def status(self) -> dict[str, object]:
        return {
            "models": {
                code: {"name": name, "state": self.states[code]} for code, name in MODELS.items()
            },
            "profiles": {
                key: sorted({code if code in ("en", "ar") else "mul" for code in codes})
                for key, codes in PROFILES.items()
            },
            "categories": list(ENTITIES),
        }

    def policy(self, settings: Settings) -> Policy:
        key = (settings.language, settings.mode)
        with self.lock:
            if key not in self.policies:
                hybrid = settings.mode == "hybrid"
                try:
                    masker = _masker(settings.language, hybrid)
                    for model in masker._ner:
                        code = model.spec.language
                        self.states[code] = "loading"
                        try:
                            model.load(local_only=True)
                        except Exception:
                            self.states[code] = "failed"
                            raise
                        self.states[code] = "loaded"
                    self.policies[key] = Policy(masker, require_ner=hybrid)
                except Exception:
                    raise GatewayError("model_unavailable", 503) from None
            return self.policies[key]


class Session(Run):
    def __init__(self, policy: Policy, settings: Settings, cancel: Event | None = None) -> None:
        super().__init__(FilePolicy(), policy, cancel)
        self.allowed = frozenset(settings.categories)
        self.operator = Replacer(settings.operator)
        self.counts: Counter[str] = Counter()
        self.kept: Counter[str] = Counter()

    def replacement(self, kind: str, value: str) -> str | None:
        # Filter after overlap resolution. A phone also matching the long-number
        # rule should appear exactly once, under its more specific category.
        if kind not in self.allowed:
            self.kept[kind] += 1
            return None
        self.counts[kind] += 1
        return self.operator(kind, value)

    def summary(self) -> dict[str, object]:
        counts = dict(self.counts)
        forced = self.result.replacements - sum(counts.values())
        if forced:
            counts["DOCUMENT_FIELD"] = forced
        return {"counts": counts, "kept": dict(self.kept)}
