"""Synthetic checks for the local Phase 2 privacy boundary."""

import asyncio
import json
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from cloakix import Masker
from cloakix.api.gateway import create_gateway_app
from cloakix.gateway import Access, Gateway, GatewayError, Message, Policy, Sessions
from cloakix.gateway.providers import HTTPProvider

OWNER = Access("alpha", "review", restore=True)
OTHER = Access("beta", "review", restore=True)
EMAIL = "pilot@example.org"
CHAT = "/v1/chat/completions"
KEY = secrets.token_urlsafe(32)
HEADERS = {"Authorization": f"Bearer {KEY}"}
MESSAGE = [Message("user", EMAIL)]


@pytest.fixture
def policy():
    return Policy(Masker(ner=False))


@pytest.fixture(params=["memory", "vault"])
def store(request, tmp_path):
    limits = {"max_per_tenant": 1, "max_pending": 1}
    if request.param == "memory":
        sessions = Sessions(**limits)
    else:
        pytest.importorskip("cryptography")
        from cloakix.gateway.encrypted import EncryptedSessions

        sessions = EncryptedSessions(str(tmp_path / "test.db"), secrets.token_bytes(32), **limits)
    try:
        yield sessions
    finally:
        sessions.close()


@pytest.mark.parametrize(
    "address",
    [
        "josé@example.org",
        "jose\u0301@example.org",
        "علي@example.org",
        "nora@مثال.إختبار",
        "रीमा@example.org",
        "O'Brien@example.org",
        "علی@نمونہ.پاکستان",
    ],
)
def test_complete_email_in_both_directions(policy, address):
    original = f"Contact {address}."
    messages = [Message("user", original)]
    seen = []

    def reply(rows):
        seen.extend(rows)
        yield original

    g = Gateway(policy, provider=reply)
    assert g.complete(OWNER, messages).text == "Contact [REDACTED]."
    assert seen == [Message("user", "Contact [REDACTED].")]
    g = Gateway(policy)
    sid = g.sessions.create(OWNER)
    assert g.complete(OWNER, messages, session_id=sid, restore=True).text == original


@pytest.mark.parametrize(
    "label",
    [
        "पासवर्ड:",
        "پاس ورڈ:",
        "Mot de passe :",
        "Passwort=",
        "Contraseña:",
        "الرقم السري:",
        "api key is",
        "access token is",
    ],
)
def test_password_assignments_block_before_egress_and_on_return(policy, label):
    marker = label + " synthetic-only"
    calls = []

    def provider(rows):
        calls.append(rows)
        yield marker

    g = Gateway(policy, provider=provider)
    with pytest.raises(GatewayError, match="policy_blocked"):
        g.complete(OWNER, [Message("user", marker)])
    assert calls == []
    with pytest.raises(GatewayError, match="policy_blocked"):
        g.complete(OWNER, MESSAGE)
    assert len(calls) == 1


def test_tenant_capacity_is_atomic_across_purposes(store):
    def create(i):
        try:
            return store.create(Access(OWNER.tenant, str(i)))
        except GatewayError as error:
            assert error.code == "session_limit"
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(create, range(8)))
    assert results.count(None) == 7
    assert store.create(OTHER)
    winner = next(i for i, sid in enumerate(results) if sid)
    store.delete(results[winner], Access(OWNER.tenant, str(winner)))
    assert store.create(OWNER)


def test_session_revoked_during_scan_stops_forwarding(policy, store, monkeypatch):
    sid = store.create(OWNER)
    calls = []
    g = Gateway(policy, sessions=store, provider=lambda rows: calls.append(rows))

    def revoke(text):
        store.delete(sid, OWNER)
        return []

    monkeypatch.setattr(policy.masker, "_policy_candidates", revoke)
    with pytest.raises(GatewayError, match="invalid_session_or_exchange"):
        g.complete(OWNER, MESSAGE, session_id=sid)
    assert not calls


def test_cancel_during_provider_discards_exchange(policy, store):
    signal = Event()
    sid = store.create(OWNER)
    calls = []

    def provider(rows):
        calls.append(rows)
        signal.set()
        yield rows[0].content

    g = Gateway(policy, sessions=store, provider=provider)
    for _ in range(2):
        with pytest.raises(GatewayError, match="request_cancelled"):
            g.complete(OWNER, MESSAGE, session_id=sid, restore=True, cancel=signal)
    assert len(calls) == 1
    # Only one exchange fits. A cancelled request must have left the slot free.
    g.provider = lambda rows: [rows[0].content]
    assert g.complete(OWNER, MESSAGE, session_id=sid, restore=True).text == EMAIL


def test_vault_refuses_to_reinitialize_a_missing_key_check(tmp_path):
    pytest.importorskip("cryptography")
    from cloakix.gateway.encrypted import EncryptedSessions

    key = secrets.token_bytes(32)
    path = str(tmp_path / "synthetic.sqlite")
    store = EncryptedSessions(path, key)
    store.create(OWNER)
    store.close()
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute("DELETE FROM sessions WHERE id='key'")
        for candidate in [secrets.token_bytes(32), key]:
            with pytest.raises(ValueError, match="Incompatible store"):
                EncryptedSessions(path, candidate)
        assert db.execute("SELECT COUNT(*) FROM sessions WHERE id='key'").fetchone() == (0,)
    finally:
        db.close()


def test_request_ambiguity_and_empty_session_routes(policy):
    calls = []
    g = Gateway(policy, provider=lambda rows: calls.append(rows))
    with TestClient(create_gateway_app(g, {KEY: OWNER}), headers=HEADERS) as c:
        msg = b'{"messages":[{"role":"user","content":"ok"}]}'
        headers = {"Content-Type": "application/json"}
        for data in [
            msg.replace(b'"ok"', b'"ok","content":"other"'),
            msg[:-1] + b',"restore":true,"restore":false}',
            msg[:-1] + b',"stream":NaN}',
            b"[]",
        ]:
            assert c.post(CHAT, content=data, headers=headers).status_code == 422
        duplicate = [("Content-Type", "application/json")] * 2
        assert c.post(CHAT, content=msg, headers=duplicate).status_code == 415
        assert c.post(CHAT, json={}, headers={"Content-Encoding": "gzip"}).status_code == 415
        assert c.post("/v1/sessions", json={}).status_code == 413
        assert c.request("DELETE", "/v1/sessions", content=msg).status_code == 413
        assert c.post(CHAT + "/", content=msg, follow_redirects=False).status_code == 404
        assert not calls


def test_duplicate_provider_fields_are_rejected(policy):
    def response(request):
        body = b'{"done":false,"done":true,"message":{"role":"assistant","content":"ok"}}'
        return httpx.Response(200, content=body)

    provider = HTTPProvider(
        "ollama", "http://localhost:11434/api/chat", "demo", transport=httpx.MockTransport(response)
    )
    with pytest.raises(GatewayError, match="provider_failed"):
        Gateway(policy, provider=provider).complete(OWNER, MESSAGE)


def test_custom_errors_and_audit_are_safe(policy, monkeypatch, caplog):
    events = []

    def fail(text):
        raise GatewayError(text, 200)

    def audit(operation, status):
        events.append((operation, status))
        if len(events) == 2:
            raise RuntimeError(EMAIL)

    monkeypatch.setattr(policy.masker, "_policy_candidates", fail)
    with TestClient(create_gateway_app(Gateway(policy), {KEY: OWNER}, audit=audit)) as c:
        for code in ("detector_unavailable", "audit_unavailable"):
            r = c.post(
                CHAT, json={"messages": [{"role": "user", "content": EMAIL}]}, headers=HEADERS
            )
            assert r.status_code == 503 and r.json() == {"error": code}
            assert r.headers["cache-control"] == "no-store"
    assert all(v not in str(events) + caplog.text for v in (EMAIL, KEY))


def test_http_disconnect_signals_inflight_worker(policy):
    # Exercise the ASGI disconnect event without opening an external socket.
    started = Event()
    stopped = Event()

    class ObservedGateway(Gateway):
        def complete(self, *args, **kwargs):
            started.set()
            if kwargs["cancel"].wait(5):
                stopped.set()
            return super().complete(*args, **kwargs)

    g = ObservedGateway(policy)
    app = create_gateway_app(g, {KEY: OWNER})

    async def exercise():
        msg = {"messages": [{"role": "user", "content": EMAIL}]}
        body = json.dumps(msg).encode()
        scope = {
            "type": "http",
            "method": "POST",
            "path": CHAT,
            "query_string": b"",
            "headers": [
                (b"content-type", b"application/json"),
                (b"authorization", ("Bearer " + KEY).encode()),
            ],
        }
        first = True

        async def receive():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": body}
            assert await asyncio.to_thread(started.wait, 5)
            return {"type": "http.disconnect"}

        async def send(message):
            assert EMAIL not in str(message)

        async with app.router.lifespan_context(app):
            await asyncio.wait_for(app(scope, receive, send), timeout=10)

    asyncio.run(exercise())
    assert stopped.is_set()


def test_local_callbacks_and_graph_checkpoints_receive_masked_input(policy):
    pytest.importorskip("langchain_core")
    pytest.importorskip("langgraph.graph")
    from langchain_core.callbacks import BaseCallbackHandler
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, MessagesState, StateGraph

    from cloakix.gateway.frameworks import invoke_masked

    events = []

    class Recorder(BaseCallbackHandler):
        def on_chain_start(self, serialized, inputs, **kwargs):
            events.append(str(inputs))

        def on_chain_end(self, outputs, **kwargs):
            events.append(str(outputs))

    graph = StateGraph(MessagesState)
    graph.add_node("reply", lambda state: {"messages": [AIMessage(content="Acknowledged")]})
    graph.add_edge(START, "reply")
    graph.add_edge("reply", END)
    compiled = graph.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "test-only"}}

    def invoke(state):
        return compiled.invoke(state, {**config, "callbacks": [Recorder()]})

    inputs = [
        SystemMessage(content="Retrieved context " + EMAIL),
        HumanMessage(content="Previous " + EMAIL, id=EMAIL),
        AIMessage(content=EMAIL, response_metadata={"trace": EMAIL}),
        ToolMessage(content=EMAIL, tool_call_id=EMAIL),
        HumanMessage(content="Repeat the summary."),
    ]
    result = invoke_masked(policy, OWNER, inputs, invoke, graph=True)
    assert result.content == "Acknowledged"
    snapshots = [str(snapshot.values) for snapshot in compiled.get_state_history(config)]
    for records in (events, snapshots):
        assert "[REDACTED]" in str(records) and EMAIL not in str(records)


def test_extended_history_and_retrieval_are_scanned(policy):
    seen = []

    def edit(messages):
        seen.extend(messages)
        yield "Edited " + messages[-1].content

    rows = [Message("system", "Retrieved context " + EMAIL)]
    rows.extend(Message(role, EMAIL) for _ in range(30) for role in ("user", "assistant"))
    rows.extend([Message("tool", EMAIL), Message("user", "Contact josé@example.org")])
    g = Gateway(policy, provider=edit)
    sid = g.sessions.create(OWNER)
    reply = g.complete(OWNER, rows, session_id=sid, restore=True, preserve_placeholders=True)
    assert len(seen) == len(rows) == 63
    assert all("example.org" not in item.content for item in seen)
    assert seen[-2].content == "[REDACTED]"
    assert reply.text == "Edited Contact josé@example.org"


def test_rotated_bearer_keys_and_tenant_rate_windows(policy):
    new_key = secrets.token_urlsafe(32)
    other_key = secrets.token_urlsafe(32)
    with TestClient(
        create_gateway_app(Gateway(policy), {new_key: OWNER, other_key: OTHER}, rpm=1)
    ) as c:
        assert c.post("/v1/sessions", headers=HEADERS).status_code == 401
        owner = {"Authorization": "Bearer " + new_key}
        assert c.post("/v1/sessions", headers=owner).status_code == 201
        assert c.post("/v1/sessions", headers=owner).status_code == 429
        other = {"Authorization": "Bearer " + other_key}
        assert c.post("/v1/sessions", headers=other).status_code == 201
