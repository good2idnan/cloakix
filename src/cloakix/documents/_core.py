"""Shared file policies and per-file state. No per-value registry is retained."""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event
from typing import Literal

from cloakix.gateway import Policy

MAX_RECORD = 65_536
MAX_JSON = 4_194_304
REDACTED = "[REDACTED]"
Action = Literal["scan", "redact", "keep"]


class DocumentError(ValueError):
    """Fixed reason code. Never include source values or parser diagnostics."""


@dataclass(frozen=True, repr=False)
class FilePolicy:
    """With no selectors, scan all string values. Otherwise edit only named fields."""

    scan: tuple[str, ...] = ()
    redact: tuple[str, ...] = ()
    link: bool = False

    def __post_init__(self) -> None:
        if type(self.link) is not bool:
            raise DocumentError("invalid_policy")
        for names in (self.scan, self.redact):
            if not isinstance(names, tuple) or any(
                not isinstance(n, str) or not n or len(n) > 1024 for n in names
            ):
                raise DocumentError("invalid_selector")
        all_names = self.scan + self.redact
        if len(all_names) != len(set(all_names)) or len(all_names) > 256:
            raise DocumentError("invalid_selector")


@dataclass
class FileResult:
    """Aggregate counts only. A JSON document counts as one record."""

    records: int = 0
    scanned_fields: int = 0
    redacted_fields: int = 0
    replacements: int = 0


class Run:
    def __init__(self, fields: FilePolicy, policy: Policy, cancel: Event | None) -> None:
        self.policy = policy
        self.actions: dict[str, Action] = dict.fromkeys(fields.scan, "scan")
        self.actions.update(dict.fromkeys(fields.redact, "redact"))
        self.key = secrets.token_bytes(32) if fields.link else None
        self.cancel = cancel
        self.result = FileResult()
        self.preview: Callable[[str, str], None] | None = None
        self.preserve_formatting = False
        self.edits: list[tuple[int, int, str]] = []
        # Formats that repeat values (Excel shared strings) set this to scan each value once.
        self.memo: dict[str, tuple[str, int, tuple[tuple[int, int, str], ...]]] | None = None

    def check(self) -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise DocumentError("cancelled")

    def apply(self, text: str, action: Action = "scan") -> str:
        self.edits.clear()
        memo = self.memo if action == "scan" and text else None
        cached = memo.get(text) if memo is not None else None
        if cached is not None:
            self.check()
            result, replacements, edits = cached
            self.result.scanned_fields += 1
            self.result.replacements += replacements
            self.edits.extend(edits)
        else:
            before = self.result.replacements
            result = self._replace(text, action)
            if memo is not None:
                memo[text] = (result, self.result.replacements - before, tuple(self.edits))
        if self.preview and text:
            self.preview(text, result)
        return result

    def replacement(self, kind: str, value: str) -> str | None:
        if self.key:
            digest = hmac.digest(self.key, value.encode(), "sha256").hex()[:32]
            return f"<PII_{digest}>"
        return REDACTED

    def _replace(self, text: str, action: Action) -> str:
        if action == "keep" or not text:
            return text
        self.check()
        if action == "redact":
            self.result.redacted_fields += 1
            self.result.replacements += 1
            return REDACTED

        if len(text) > MAX_RECORD:
            raise DocumentError("record_limit")
        self.result.scanned_fields += 1
        try:
            decisions = self.policy.decisions(text, "input")
        except Exception:
            raise DocumentError("scan_failed") from None
        parts: list[str] = []
        previous = 0
        for d in decisions:
            if d.action == "block":
                raise DocumentError("policy_blocked")
            replacement = (
                self.replacement(d.primary, text[d.start : d.end])
                if d.action == "mask"
                else REDACTED
            )
            if replacement is None:
                continue
            parts.extend((text[previous : d.start], replacement))
            if self.preserve_formatting:
                self.edits.append((d.start, d.end, replacement))
            self.result.replacements += 1
            previous = d.end
        parts.append(text[previous:])
        return "".join(parts)
