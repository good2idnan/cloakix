"""Server-side decisions on unfiltered evidence. No provider I/O."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from cloakix.masker import Masker
from cloakix.merge import resolve
from cloakix.normalize import normalize
from cloakix.recognizers.base import Detection

Direction = Literal["input", "output"]
Action = Literal["allow", "detect", "mask", "redact", "block"]
_ACTIONS = ("allow", "detect", "mask", "redact", "block")
# Cover internationalized names, apostrophes and single-label mailboxes in
# gateway scans. Map combining marks to letters without changing scan offsets.
_MAILBOX = re.compile(
    r"(?<![\w.%+\-])(?<!\w['’])[\w%+\-]+(?:[.'’][\w%+\-]+)*@"
    r"(?:[\w\-]+\.)*[^\W\d_][\w\-]*(?![\w\-]|\.[\w\-])"
)

# These signals block a whole message, so we need no capture of the secret itself.
SECRETS = {
    "API_KEY": re.compile(
        r"""(?ix)\b(?:x[-_ ]?)?api[-_ ]?key["']?\s*(?:[:=]|\bis\b)\s*\S|"""
        r"\b(?:sk-(?:proj-)?|gh[pousr]_|github_pat_|hf_)[a-z0-9_-]{16,}"
    ),
    "ACCESS_TOKEN": re.compile(
        r"(?ix)\bbearer\s+\S|"
        r"""\b(?:(?:access|refresh|id)[-_ ]?)?token["']?\s*(?:[:=]|\bis\b)\s*\S|"""
        r"\beyJ[a-z0-9_-]{6,}\.[a-z0-9_-]+\.[a-z0-9_-]+"
    ),
    "PASSWORD": re.compile(
        r"(?i)\b(?:password|passphrase|passwd|pwd|كلمة\s*المرور|الرقم\s*السري|"
        r"پاس\s*ورڈ|पासवर्ड|mot\s+de\s+passe|passwort|contraseña)"
        r"""["']?\s*(?:[:=]|\bis\b)\s*\S"""
    ),
    "CREDENTIAL": re.compile(
        r"""(?i)\b(?:authorization|client[-_ ]?secret|credentials?)["']?\s*[:=]\s*\S"""
        r"|-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|://[^\s/:@]+:[^\s/@]+@"
    ),
}


class GatewayError(Exception):
    """Only fixed codes are safe to surface from the gateway."""

    def __init__(self, code: str, status: int = 400):
        self.code = code
        self.status = status
        super().__init__(code)


@dataclass(frozen=True)
class Rule:
    action: Action
    threshold: float = 0.0

    def __post_init__(self) -> None:
        if (
            self.action not in _ACTIONS
            or isinstance(self.threshold, bool)
            or not (math.isfinite(self.threshold) and 0 <= self.threshold <= 1)
        ):
            raise ValueError("Invalid gateway rule")


@dataclass(frozen=True)
class Decision:
    start: int
    end: int
    action: Action
    types: frozenset[str]
    on_return: Action = "mask"
    primary: str = ""


class Policy:
    """Thresholds can escalate protection. Falling below one retains default masking."""

    def __init__(
        self,
        masker: Masker,
        *,
        inbound: Mapping[str, Rule] | None = None,
        outbound: Mapping[str, Rule] | None = None,
        require_ner: bool = False,
    ):
        if require_ner and not masker.ner_enabled:
            raise ValueError("Required NER unavailable")
        self.masker = masker
        self.require_ner = require_ner
        self.rules: dict[Direction, Mapping[str, Rule]] = {}
        direction: Direction
        for direction, rules in (("input", inbound), ("output", outbound)):
            copied = dict(rules or {})
            for kind, rule in copied.items():
                if kind not in masker.entity_catalog or not isinstance(rule, Rule):
                    raise ValueError("Unknown gateway rule")
            self.rules[direction] = MappingProxyType(copied)

    def decisions(self, text: str, direction: Direction, *, strict: bool = True) -> list[Decision]:
        rules = self.rules[direction]
        if self.require_ner and not self.masker.ner_enabled:
            raise GatewayError("detector_unavailable", 503)
        norm = normalize(text)
        secrets = [
            Decision(*norm.to_original(*m.span()), "block", frozenset([kind]))
            for kind, regex in SECRETS.items()
            if (m := regex.search(norm.text))
        ]
        if secrets:
            return secrets
        try:
            evidence = self.masker._policy_candidates(text)
        except Exception:
            # Custom recognizers can raise exceptions containing the original text.
            raise GatewayError("detector_unavailable", 503) from None
        if "@" in norm.text:
            mailbox_text = "".join(
                "a" if unicodedata.category(c).startswith("M") else c for c in norm.text
            )
            evidence.extend(
                Detection("EMAIL", *norm.to_original(*match.span()), 0.8, "gateway_email")
                for match in _MAILBOX.finditer(mailbox_text)
            )
        evidence.sort(key=lambda e: e.start)
        # The merger supplies disjoint covers including adjacent name components.
        # Revisit ALL contributors inside each cover, regardless of winning type.
        result = []
        cursor = 0
        for span in resolve(evidence, text, self.masker._ranks):
            action: Action = "mask" if strict else "allow"
            on_return: Action = "mask"
            kinds = set()
            while cursor < len(evidence) and evidence[cursor].start < span.end:
                item = evidence[cursor]
                cursor += 1
                kinds.add(item.type)
                rule = rules.get(item.type)
                selected: Action = "mask"
                if rule and item.score >= rule.threshold:
                    selected = rule.action
                if _ACTIONS.index(selected) > _ACTIONS.index(action):
                    action = selected
                # A placeholder must not bypass an outbound rule on its original type.
                output = self.rules["output"].get(item.type)
                if output and item.score >= output.threshold:
                    on_return = max(on_return, output.action, key=_ACTIONS.index)
            result.append(
                Decision(span.start, span.end, action, frozenset(kinds), on_return, span.type)
            )
        return result
