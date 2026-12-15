"""Text-only gateway. Providers receive only server-projected, scanned messages."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from threading import Event
from types import MappingProxyType

from cloakix.normalize import normalize

from .policy import GatewayError, Policy
from .sessions import TOKEN, Access, Sessions, placeholder

MAX_TEXT = 20_000
MAX_TOTAL = 64_000
MAX_MESSAGES = 64
_PRESERVE = (
    "Keep every placeholder in double square brackets exactly as written, "
    "including repeated occurrences. Preserve their order."
)


@dataclass(frozen=True, repr=False)
class Message:
    role: str
    content: str


@dataclass(frozen=True, repr=False)
class Reply:
    text: str
    exchange_id: str | None = None


Provider = Callable[[tuple[Message, ...]], Iterable[str]]


def echo(messages: tuple[Message, ...]) -> Iterable[str]:
    """Offline diagnostic transport. The last message is already masked."""
    yield messages[-1].content


def _validate(text: str, limit: int = MAX_TEXT) -> None:
    if not isinstance(text, str) or not text or len(text) > limit or "\x00" in text:
        raise GatewayError("invalid_content", 422)
    try:
        text.encode("utf8")
    except UnicodeError:
        raise GatewayError("invalid_content", 422) from None


def _buffer(chunks: Iterable[str]) -> str:
    parts: list[str] = []
    size = 0
    if isinstance(chunks, str):
        chunks = (chunks,)
    for chunk in chunks:
        if not isinstance(chunk, str) or len(parts) >= MAX_TEXT:
            raise GatewayError("invalid_provider_reply", 502)
        size += len(chunk)
        if size > MAX_TEXT:
            raise GatewayError("invalid_provider_reply", 502)
        parts.append(chunk)
    result = "".join(parts)
    _validate(result)
    return result


@dataclass(repr=False)
class _Exchange:
    values: dict[str, str] = field(default_factory=dict)
    blocked: set[str] = field(default_factory=set)
    redacted: set[str] = field(default_factory=set)


class Gateway:
    """Create one instance per trusted destination. SDK callers supply trusted identities."""

    def __init__(
        self,
        policy: Policy,
        *,
        provider: Provider = echo,
        sessions: Sessions | None = None,
        tenants: Mapping[str, Policy] | None = None,
    ):
        self.policy = policy
        self.tenants = MappingProxyType(dict(tenants or {}))
        self.provider = provider
        self.sessions = sessions if sessions is not None else Sessions()

    @staticmethod
    def _protect(
        text: str, policy: Policy, ctx: _Exchange, seed: str | None, *, output: bool = False
    ) -> str:
        # Ignore legitimate placeholders during detection but never split a scan
        # at their boundaries. Unknown tokens cannot enter or leave a request.
        def conceal(token: str) -> str:
            if not output or token not in ctx.values:
                raise GatewayError("unissued_placeholder", 422)
            if token in ctx.blocked:
                raise GatewayError("policy_blocked", 403)
            return "?" * len(token)

        scan = TOKEN.sub(lambda m: conceal(m[0]), text)
        if "[[cx_" in normalize(scan).text.lower():
            raise GatewayError("reserved_placeholder", 422)
        pieces = []
        pos = 0
        for decision in policy.decisions(scan, "output" if output else "input"):
            if decision.action == "block":
                raise GatewayError("policy_blocked", 403)
            start, end = decision.start, decision.end
            if scan[start:end] != text[start:end]:
                raise GatewayError("ambiguous_placeholder", 422)
            pieces.append(text[pos:start])
            if not output and seed and decision.action == "mask":
                raw = text[start:end]
                token = placeholder(seed, raw)
                if ctx.values.setdefault(token, raw) != raw:
                    raise GatewayError("placeholder_conflict")
                if decision.on_return == "block":
                    ctx.blocked.add(token)
                if decision.on_return == "redact":
                    ctx.redacted.add(token)
                pieces.append(token)
            else:
                pieces.append("[REDACTED]")
            pos = end
        pieces.append(text[pos:])
        result = "".join(pieces)
        if output:
            result = TOKEN.sub(lambda m: "[REDACTED]" if m[0] in ctx.redacted else m[0], result)
        return result

    def prepare(self, access: Access, messages: Sequence[Message]) -> tuple[Message, ...]:
        """Irreversible projection for framework callbacks and stored history."""
        return self._prepare(access, messages, None, _Exchange())

    def _prepare(
        self,
        access: Access,
        messages: Sequence[Message],
        seed: str | None,
        ctx: _Exchange,
        *,
        preserve_placeholders: bool = False,
    ) -> tuple[Message, ...]:
        if not access.mask:
            raise GatewayError("forbidden", 403)
        if not 1 <= len(messages) <= MAX_MESSAGES:
            raise GatewayError("invalid_messages", 422)
        policy = self.tenants.get(access.tenant, self.policy)
        safe = []
        total = 0
        for item in messages:
            if type(item) is not Message or item.role not in (
                "system",
                "user",
                "assistant",
                "tool",
            ):
                raise GatewayError("unsupported_message", 422)
            _validate(item.content)
            text = self._protect(item.content, policy, ctx, None if item.role == "tool" else seed)
            total += max(len(item.content), len(text))
            if total > MAX_TOTAL or len(text) > MAX_TEXT or len(ctx.values) > 512:
                raise GatewayError("payload_limit", 413)
            safe.append(Message(item.role, text))
        if preserve_placeholders:
            if safe[-1].role != "user":
                raise GatewayError("invalid_preservation", 422)
            if TOKEN.search(safe[-1].content):
                # Only the final user message is being transformed. Keep any
                # existing instructions and count the added text against limits.
                if safe[0].role == "system":
                    safe[0] = Message("system", safe[0].content + " " + _PRESERVE)
                    total += len(_PRESERVE) + 1
                else:
                    safe.insert(0, Message("system", _PRESERVE))
                    total += len(_PRESERVE)
                if len(safe) > MAX_MESSAGES or len(safe[0].content) > MAX_TEXT or total > MAX_TOTAL:
                    raise GatewayError("payload_limit", 413)
        return tuple(safe)

    def complete(
        self,
        access: Access,
        messages: Sequence[Message],
        *,
        session_id: str | None = None,
        restore: bool = False,
        preserve_placeholders: bool = False,
        cancel: Event | None = None,
    ) -> Reply:
        if type(restore) is not bool:
            raise GatewayError("invalid_restore", 422)
        if type(preserve_placeholders) is not bool or (
            preserve_placeholders and session_id is None
        ):
            raise GatewayError("invalid_preservation", 422)
        if not access.mask or (restore and (not access.restore or session_id is None)):
            raise GatewayError("forbidden", 403)
        if cancel is not None and cancel.is_set():
            raise GatewayError("request_cancelled", 409)
        ctx = _Exchange()
        seed = self.sessions._seed(session_id, access) if session_id is not None else None
        safe = self._prepare(
            access, messages, seed, ctx, preserve_placeholders=preserve_placeholders
        )
        # A long scan can outlive the session or a client connection.
        if session_id is not None and self.sessions._seed(session_id, access) != seed:
            raise GatewayError("invalid_session_or_exchange", 403)
        if cancel is not None and cancel.is_set():
            raise GatewayError("request_cancelled", 409)
        try:
            answer = _buffer(self.provider(safe))
        except Exception:
            raise GatewayError("provider_failed", 502) from None
        if cancel is not None and cancel.is_set():
            raise GatewayError("request_cancelled", 409)
        policy = self.tenants.get(access.tenant, self.policy)
        masked = self._protect(answer, policy, ctx, None, output=True)
        _validate(masked)
        # Compare the provider's sequence before intentional output redactions.
        # Never guess a missing value or borrow a token from earlier history.
        if preserve_placeholders and TOKEN.findall(answer) != TOKEN.findall(safe[-1].content):
            raise GatewayError("placeholder_mismatch", 502)
        if session_id is None:
            return Reply(masked)
        expansion = sum(len(ctx.values[m[0]]) - len(m[0]) for m in TOKEN.finditer(masked))
        if len(masked) + expansion > MAX_TEXT:
            raise GatewayError("payload_limit", 413)
        exchange = self.sessions._issue(session_id, access, masked, ctx.values, cancel)
        if restore:
            return Reply(self.sessions.restore(session_id, access, exchange, masked))
        return Reply(masked, exchange)
