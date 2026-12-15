"""Short-lived, scope-bound mappings. No state is created for ordinary chat."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Event, RLock

from .policy import GatewayError

TOKEN = re.compile(r"\[\[cx_[a-p]{32}\]\]")
ID = re.compile("[0-9a-f]{48}")
_LETTERS = str.maketrans("0123456789abcdef", "abcdefghijklmnop")


@dataclass(frozen=True)
class Access:
    """Trusted identity and permissions supplied by the application, never by request JSON."""

    tenant: str
    purpose: str
    mask: bool = True
    restore: bool = False

    def __post_init__(self) -> None:
        if not all(
            isinstance(v, str) and v.strip() and len(v) <= 128 for v in (self.tenant, self.purpose)
        ):
            raise ValueError("Missing tenant or purpose")
        if not isinstance(self.mask, bool) or not isinstance(self.restore, bool):
            raise ValueError("Invalid permissions")


@dataclass(repr=False)
class State:
    scope: str
    expires: float
    seed: str
    pending: dict[str, tuple[str, dict[str, str]]] = field(default_factory=dict)
    # Older encrypted records have no tenant digest. Count them conservatively
    # against each tenant's limit until their existing expiry.
    tenant_digest: str = ""


def placeholder(seed: str, original: str) -> str:
    # Use letters so model-independent numeric detectors do not match the token.
    digest = hmac.digest(bytes.fromhex(seed), original.encode(), "sha256").hex()[:32]
    return "[[cx_" + digest.translate(_LETTERS) + "]]"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _invalid() -> GatewayError:
    return GatewayError("invalid_session_or_exchange", 403)


class Sessions:
    """Single-process store. Never hold a lock during inference or provider I/O."""

    def __init__(
        self,
        *,
        ttl: int = 300,
        max_sessions: int = 128,
        max_per_tenant: int = 32,
        max_pending: int = 16,
        max_bytes: int = 65536,
        clock: Callable[[], float] = time.time,
    ):
        limits = (ttl, max_sessions, max_per_tenant, max_pending, max_bytes)
        if any(type(v) is not int or v < 1 for v in limits):
            raise ValueError("Invalid session limit")
        self.ttl = ttl
        self.max_sessions = max_sessions
        self.max_per_tenant = max_per_tenant
        self.max_pending = max_pending
        self.max_bytes = max_bytes
        self.clock = clock
        self._lock = RLock()
        self._records: dict[str, State] = {}

    @contextmanager
    def _transaction(self, sid: str, *, creating: str | None = None) -> Iterator[dict[str, State]]:
        with self._lock:
            now = self.clock()
            for key in [k for k, v in self._records.items() if now >= v.expires]:
                del self._records[key]
            if creating is not None:
                self._check_capacity([s.tenant_digest for s in self._records.values()], creating)
            yield self._records

    def _check_capacity(self, active: list[str], tenant: str) -> None:
        if (
            len(active) >= self.max_sessions
            or sum(digest in ("", tenant) for digest in active) >= self.max_per_tenant
        ):
            raise GatewayError("session_limit", 429)

    def cleanup(self) -> None:
        with self._transaction(""):
            pass

    def close(self) -> None:
        with self._lock:
            self._records.clear()

    def create(self, access: Access) -> str:
        if not access.mask:
            raise GatewayError("forbidden", 403)
        sid = secrets.token_hex(24)
        tenant = _digest(access.tenant)
        with self._transaction(sid, creating=tenant) as records:
            records[sid] = State(
                self._scope(access),
                self.clock() + self.ttl,
                secrets.token_hex(32),
                tenant_digest=tenant,
            )
        return sid

    @staticmethod
    def _scope(access: Access) -> str:
        return _digest(json.dumps([access.tenant, access.purpose]))

    def _check(self, records: dict[str, State], sid: str, access: Access) -> State:
        state = records.get(sid)
        if (
            state is None
            or not ID.fullmatch(sid)
            or self.clock() >= state.expires
            or not hmac.compare_digest(state.scope, self._scope(access))
        ):
            raise _invalid()
        return state

    def delete(self, sid: str, access: Access) -> None:
        if not access.mask:
            raise GatewayError("forbidden", 403)
        with self._transaction(sid) as records:
            self._check(records, sid, access)
            del records[sid]

    def _seed(self, sid: str, access: Access) -> str:
        with self._transaction(sid) as records:
            state = self._check(records, sid, access)
            if len(state.pending) >= self.max_pending:
                raise GatewayError("exchange_limit", 429)
            return state.seed

    def _issue(
        self, sid: str, access: Access, answer: str, values: dict[str, str], cancel: Event | None
    ) -> str:
        # Revalidate after the provider returns. Persist only mappings referenced in the answer.
        exchange = secrets.token_hex(24)
        with self._transaction(sid) as records:
            state = self._check(records, sid, access)
            if len(state.pending) >= self.max_pending:
                raise GatewayError("exchange_limit", 429)
            used = {token: values[token] for token in TOKEN.findall(answer)}
            entry = (_digest(answer), used)
            if len(json.dumps({**state.pending, exchange: entry}).encode()) > self.max_bytes:
                raise GatewayError("exchange_limit", 429)
            if cancel is not None and cancel.is_set():
                raise GatewayError("request_cancelled", 409)
            state.pending[exchange] = entry
        return exchange

    def restore(self, sid: str, access: Access, exchange: str, answer: str) -> str:
        """Consume a single exact, scanned answer. Arbitrary replacement is never offered."""
        if not access.restore:
            raise GatewayError("forbidden", 403)
        with self._transaction(sid) as records:
            state = self._check(records, sid, access)
            entry = state.pending.get(exchange)
            if not entry or not hmac.compare_digest(entry[0], _digest(answer)):
                raise _invalid()
            result = TOKEN.sub(lambda m: entry[1][m[0]], answer)
            del state.pending[exchange]
            return result
