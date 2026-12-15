"""Optional SQLite session store with application-supplied AES-256-GCM keys."""

from __future__ import annotations

import json
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .sessions import Sessions, State, _digest


def _cipher(key: bytes) -> AESGCM:
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("Expected 32-byte encryption key")
    return AESGCM(key)


def _seal(cipher: AESGCM, data: bytes, identity: str) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + cipher.encrypt(nonce, data, identity.encode())


def _open(cipher: AESGCM, blob: bytes, identity: str) -> bytes:
    return cipher.decrypt(blob[:12], blob[12:], identity.encode())


class EncryptedSessions(Sessions):
    """One connection per instance. Bind ciphertext to a version and session digest."""

    def __init__(self, path: str, key: bytes, **limits: Any):
        super().__init__(**limits)
        self._aes = _cipher(key)
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA secure_delete=ON")
        try:
            with self._atomic(initialize=True):
                pass
        except Exception:
            self._db.close()
            raise

    @contextmanager
    def _atomic(self, *, initialize: bool = False) -> Iterator[None]:
        # An instance holding a stale key after rotation must refuse even new writes.
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            # Create the schema and key check together. A missing check on an
            # existing store indicates damage and must never initialize a new key.
            if (
                initialize
                and not self._db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
                ).fetchone()
            ):
                self._db.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, data BLOB NOT NULL)")
                self._db.execute(
                    "INSERT INTO sessions VALUES ('key',?)",
                    (_seal(self._aes, b"v1", "key"),),
                )
            row = self._db.execute("SELECT data FROM sessions WHERE id='key'").fetchone()
            if not row or _open(self._aes, row[0], "key") != b"v1":
                raise ValueError("Incompatible store")
            yield

    @contextmanager
    def _transaction(self, sid: str, *, creating: str | None = None) -> Iterator[dict[str, State]]:
        identity = "v1:" + _digest(sid)
        with self._atomic():
            records: dict[str, State] = {}
            # Expiry is authenticated too. Sweep the bounded store on cleanup and create.
            if creating is not None or not sid:
                rows = self._db.execute("SELECT id,data FROM sessions WHERE id!='key'").fetchall()
            else:
                rows = self._db.execute(
                    "SELECT id,data FROM sessions WHERE id=?", (identity,)
                ).fetchall()
            active = []
            for identifier, blob in rows:
                state = State(**json.loads(_open(self._aes, blob, identifier)))
                if self.clock() >= state.expires:
                    self._db.execute("DELETE FROM sessions WHERE id=?", (identifier,))
                    continue
                if creating is not None:
                    active.append(state.tenant_digest)
                if identifier == identity:
                    records[sid] = state
            if creating is not None:
                self._check_capacity(active, creating)
            yield records
            if sid and sid in records:
                data = json.dumps(asdict(records[sid])).encode()
                self._db.execute(
                    "INSERT OR REPLACE INTO sessions VALUES (?,?)",
                    (identity, _seal(self._aes, data, identity)),
                )
            elif sid:
                self._db.execute("DELETE FROM sessions WHERE id=?", (identity,))

    def rotate(self, key: bytes) -> None:
        replacement = _cipher(key)
        with self._lock:
            with self._atomic():
                for identifier, blob in self._db.execute("SELECT id,data FROM sessions").fetchall():
                    clear = _open(self._aes, blob, identifier)
                    self._db.execute(
                        "UPDATE sessions SET data=? WHERE id=?",
                        (_seal(replacement, clear, identifier), identifier),
                    )
            self._aes = replacement

    def close(self) -> None:
        with self._lock:
            self._db.close()
