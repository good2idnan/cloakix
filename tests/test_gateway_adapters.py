"""No network calls. Exercise wire formats, encrypted restart and framework boundaries."""

import json
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from cloakix import Masker
from cloakix.gateway import Access, Gateway, GatewayError, Message, Policy
from cloakix.gateway.providers import HTTPProvider

RAW = "synthetic@example.org"
MESSAGES = [Message("system", RAW), Message("user", "Send to " + RAW)]
OWNER = Access("example", "chat", restore=True)


@pytest.fixture
def policy():
    return Policy(Masker(ner=False))


@pytest.mark.parametrize(
    "dialect,header",
    [
        ("openai", "authorization"),
        ("ollama", "authorization"),
        ("anthropic", "x-api-key"),
        ("gemini", "x-goog-api-key"),
    ],
)
def test_adapters(policy, dialect, header):
    calls = []
    secret = secrets.token_hex(24)

    def respond(request):
        calls.append(request)
        data = json.loads(request.content)
        assert secret in request.headers[header]
        assert secret not in str(request.url)
        assert RAW not in str(data)
        assert str(data).count("[REDACTED]") == 2
        if dialect == "anthropic":
            assert data["system"] == "[REDACTED]"
            response = {
                "role": "assistant",
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": RAW}],
            }
        elif dialect == "gemini":
            assert data["systemInstruction"]["parts"][0]["text"] == "[REDACTED]"
            response = {
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "role": "model",
                            "parts": [{"text": "synthetic@"}, {"text": "example.org"}],
                        },
                    }
                ]
            }
        else:
            assert data["stream"] is False
            msg = {"role": "assistant", "content": RAW}
            response = (
                {"message": msg, "done": True}
                if dialect == "ollama"
                else {"choices": [{"message": msg, "finish_reason": "stop"}]}
            )
        return httpx.Response(200, json=response)

    adapter = HTTPProvider(
        dialect,
        "https://test.invalid/chat",
        "pinned",
        credential=lambda: secret,
        transport=httpx.MockTransport(respond),
    )
    g = Gateway(policy, provider=adapter)
    assert g.complete(OWNER, MESSAGES).text == "[REDACTED]"
    for row in [Message("tool", RAW), Message("user", "password=demo")]:
        with pytest.raises(GatewayError):
            g.complete(OWNER, [row])
    assert len(calls) == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://remote.invalid",
        "https://u:p@example.invalid",
        "https://example.invalid?token=secret",
        "file:///tmp/path",
        "https://invalid\\path",
    ],
)
def test_endpoint_validation(url):
    with pytest.raises(ValueError):
        HTTPProvider("ollama", url, "example")


@pytest.mark.parametrize(
    "invalid",
    [
        httpx.Response(302, headers={"Location": "https://elsewhere.invalid"}),
        httpx.Response(500, text=RAW),
        httpx.Response(200, content=b"x" * 262145),
        httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": RAW,
                            "tool_calls": [{"raw": RAW}],
                        },
                    }
                ]
            },
        ),
        httpx.Response(200, json={"choices": [{"finish_reason": "length"}]}),
        httpx.Response(200, json={"error": RAW}),
    ],
)
def test_invalid_provider(policy, invalid):
    calls = []

    def handler(request):
        calls.append(request)
        return invalid

    adapter = HTTPProvider(
        "openai",
        "https://provider.invalid/v1/chat/completions",
        "example",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(GatewayError, match="provider_failed"):
        Gateway(policy, provider=adapter).complete(OWNER, MESSAGES)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "dialect,endpoint,read_timeout",
    [
        ("ollama", "http://127.0.0.1:11434/api/chat", 120),
        ("ollama", "http://localhost:11434/api/chat", 120),
        ("ollama", "http://[::1]:11434/api/chat", 120),
        ("ollama", "https://provider.invalid/api/chat", 20),
        ("openai", "http://localhost:1234/v1/chat/completions", 20),
    ],
)
def test_only_local_ollama_gets_a_longer_read_timeout(policy, dialect, endpoint, read_timeout):
    attempts = []

    def stalled(request):
        attempts.append(request.extensions["timeout"])
        raise httpx.ReadTimeout("simulated timeout", request=request)

    adapter = HTTPProvider(dialect, endpoint, "example", transport=httpx.MockTransport(stalled))
    with pytest.raises(GatewayError, match="provider_failed"):
        Gateway(policy, provider=adapter).complete(OWNER, MESSAGES)
    assert attempts == [{"connect": 20, "read": read_timeout, "write": 20, "pool": 20}]


@pytest.mark.parametrize("dialect", ["ollama", "openai"])
def test_ollama_sampling_changes_only_for_reversible_tokens(policy, dialect):
    payloads = []

    def handler(request):
        data = json.loads(request.content)
        payloads.append(data)
        reply = {"role": "assistant", "content": data["messages"][-1]["content"]}
        if dialect == "ollama":
            return httpx.Response(200, json={"done": True, "message": reply})
        return httpx.Response(200, json={"choices": [{"message": reply, "finish_reason": "stop"}]})

    adapter = HTTPProvider(
        dialect, "http://127.0.0.1:11434/api/chat", "local", transport=httpx.MockTransport(handler)
    )
    g = Gateway(policy, provider=adapter)
    sid = g.sessions.create(OWNER)
    g.complete(OWNER, MESSAGES)
    g.complete(OWNER, [Message("user", "hello")], session_id=sid, preserve_placeholders=True)
    result = g.complete(OWNER, MESSAGES, session_id=sid, preserve_placeholders=True, restore=True)
    assert result.text == MESSAGES[-1].content
    assert len(payloads) == 3 and RAW not in str(payloads)
    assert "options" not in payloads[0] and "options" not in payloads[1]
    assert len(payloads[1]["messages"]) == 1
    if dialect == "ollama":
        assert payloads[2]["options"] == {"temperature": 0, "repeat_penalty": 1.0}
    else:
        assert "options" not in payloads[2]


def test_vault_restart_rotation_and_expiry(tmp_path, policy):
    pytest.importorskip("cryptography")
    from cryptography.exceptions import InvalidTag

    from cloakix.gateway.encrypted import EncryptedSessions

    path = tmp_path / "vault.sqlite"
    old, new = secrets.token_bytes(32), secrets.token_bytes(32)
    with pytest.raises(ValueError):
        EncryptedSessions(str(path), b"no")
    now = [100.0]

    def open_store(key):
        return EncryptedSessions(str(path), key, ttl=10, max_sessions=1, clock=lambda: now[0])

    store = open_store(old)
    sid = store.create(OWNER)
    reply = Gateway(policy, sessions=store).complete(OWNER, MESSAGES, session_id=sid)
    with pytest.raises(GatewayError):
        store.create(OWNER)
    store.close()
    assert all(
        x.encode() not in path.read_bytes() for x in (RAW, sid, reply.text, reply.exchange_id)
    )
    store = open_store(old)
    stale = open_store(old)
    store.rotate(new)
    with pytest.raises(InvalidTag):
        stale.cleanup()
    stale.close()
    store.close()
    with pytest.raises(InvalidTag):
        open_store(old)
    store = open_store(new)
    assert store.restore(sid, OWNER, reply.exchange_id, reply.text) == "Send to " + RAW
    with pytest.raises(GatewayError):
        store.restore(sid, OWNER, reply.exchange_id, reply.text)
    store.delete(sid, OWNER)
    sid = store.create(OWNER)
    now[0] += 10
    store.cleanup()
    with pytest.raises(GatewayError):
        store.delete(sid, OWNER)
    store.create(OWNER)
    store.close()
    with sqlite3.connect(path) as db:
        db.execute("UPDATE sessions SET data=randomblob(40) WHERE id!='key'")
    db.close()
    store = open_store(new)
    with pytest.raises(InvalidTag):
        store.cleanup()
    store.close()


def test_vault_concurrent_restoration_across_connections(tmp_path, policy):
    pytest.importorskip("cryptography")
    from cloakix.gateway.encrypted import EncryptedSessions

    path, key = str(tmp_path / "shared.sqlite"), secrets.token_bytes(32)
    stores = [EncryptedSessions(path, key) for _ in range(2)]
    try:
        sid = stores[0].create(OWNER)
        reply = Gateway(policy, sessions=stores[0]).complete(OWNER, MESSAGES, session_id=sid)

        def redeem(store):
            try:
                return store.restore(sid, OWNER, reply.exchange_id, reply.text)
            except GatewayError as exc:
                assert exc.code == "invalid_session_or_exchange"
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            answers = list(pool.map(redeem, stores * 4))
        assert answers.count("Send to " + RAW) == 1
        assert answers.count(None) == 7
    finally:
        for store in stores:
            store.close()


def test_vault_interrupted_rotation_rolls_back(tmp_path, policy, monkeypatch):
    pytest.importorskip("cryptography")
    from cloakix.gateway import encrypted

    path, key = str(tmp_path / "rotate.sqlite"), secrets.token_bytes(32)
    store = encrypted.EncryptedSessions(path, key)
    sid = store.create(OWNER)
    reply = Gateway(policy, sessions=store).complete(OWNER, MESSAGES, session_id=sid)
    seal = encrypted._seal
    calls = 0

    def interrupted(*args):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("aborted")
        return seal(*args)

    with monkeypatch.context() as patch:
        patch.setattr(encrypted, "_seal", interrupted)
        with pytest.raises(RuntimeError, match="aborted"):
            store.rotate(secrets.token_bytes(32))
    store.close()
    reopened = encrypted.EncryptedSessions(path, key)
    try:
        assert reopened.restore(sid, OWNER, reply.exchange_id, reply.text) == "Send to " + RAW
    finally:
        reopened.close()


def test_frameworks(policy):
    pytest.importorskip("langchain_core")
    pytest.importorskip("langgraph.graph")
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langchain_core.runnables import RunnableLambda
    from langgraph.graph import END, START, MessagesState, StateGraph

    from cloakix.gateway.frameworks import invoke_masked

    seen = []

    def run(rows):
        seen.extend(rows)
        return AIMessage(content="Contact " + RAW)

    inputs = [HumanMessage(content=RAW, name=RAW), ToolMessage(content=RAW, tool_call_id=RAW)]
    output = invoke_masked(policy, OWNER, inputs, RunnableLambda(run).invoke)
    assert output.content == "Contact [REDACTED]"
    assert RAW not in str(seen)
    graph = StateGraph(MessagesState)
    graph.add_node("reply", lambda state: {"messages": [run(state["messages"])]})
    graph.add_edge(START, "reply")
    graph.add_edge("reply", END)
    result = invoke_masked(policy, OWNER, inputs, graph.compile().invoke, graph=True)
    assert result.content == output.content and len(seen) == 4 and RAW not in str(seen)
    for row in [
        AIMessage(content="", tool_calls=[{"name": "f", "args": {"x": RAW}, "id": "1"}]),
        HumanMessage(content=[{"type": "text", "text": RAW}]),
        ToolMessage(content="text", tool_call_id="42", artifact=RAW),
    ]:
        with pytest.raises(GatewayError):
            invoke_masked(policy, OWNER, [row], run)
    assert len(seen) == 4
