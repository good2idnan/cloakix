"""Synthetic SDK and HTTP gateway contracts, including negative cases."""

import json
import secrets
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from cloakix import Masker
from cloakix.api.gateway import create_gateway_app, from_env
from cloakix.gateway import Access, Gateway, GatewayError, Message, Policy, Rule, Sessions
from cloakix.gateway.sessions import TOKEN
from cloakix.recognizers.base import Detection

FULL = Access("alpha", "clinical", restore=True)
WRITE = Access("alpha", "clinical")
READ = Access("alpha", "clinical", mask=False, restore=True)
OTHER = Access("beta", "clinical", restore=True)
PURPOSE = Access("alpha", "billing", restore=True)
MAIL = "patient@example.org"
SID = "X-Cloakix-Session"
CHAT = "/v1/chat/completions"
KEYS = {secrets.token_hex(32): x for x in (FULL, WRITE, READ, OTHER, PURPOSE)}


def headers(who=FULL, sid=None):
    key = next(k for k, v in KEYS.items() if v == who)
    return {"Authorization": "Bearer " + key, **({SID: sid} if sid is not None else {})}


def body(text=MAIL, **kwargs):
    return {"messages": [{"role": "user", "content": text}], **kwargs}


def send(g, text=MAIL, access=FULL, **kwargs):
    return g.complete(access, [Message("user", text)], **kwargs)


@pytest.fixture
def policy():
    return Policy(Masker(languages=["en", "hi", "ur", "ar"], ner=False))


@pytest.mark.parametrize(
    "value,kind",
    [
        ("api_key = synthetic-id", "API_KEY"),
        ("X-API-Key: sample", "API_KEY"),
        ('{"password": "secret test"}', "PASSWORD"),
        ("كلمة المرور: اختبار", "PASSWORD"),
        ("p\u200bassword=demo", "PASSWORD"),
        ("access_token=synthetic", "ACCESS_TOKEN"),
        ("Bearer synthetic", "ACCESS_TOKEN"),
        ("-----BEGIN PRIVATE KEY-----", "CREDENTIAL"),
        ("client_secret: example", "CREDENTIAL"),
        ("https://user:test@example.org", "CREDENTIAL"),
        ("Authorization: Basic example", "CREDENTIAL"),
        ("sk-" + "x" * 24, "API_KEY"),
    ],
)
def test_secrets_block_before_provider(policy, value, kind):
    calls = []
    assert kind in set().union(*(d.types for d in policy.decisions(value, "input")))
    g = Gateway(policy, provider=lambda rows: calls.append(rows))
    with pytest.raises(GatewayError, match="blocked"):
        send(g, value)
    assert calls == []


def test_all_evidence_and_directional_policy(monkeypatch):
    m = Masker(ner=False, entities=[], score_threshold=1, operator="mask")
    assert not m.analyze(MAIL)
    p = Policy(m, inbound={"EMAIL": Rule("allow")}, outbound={"EMAIL": Rule("block")})
    assert p.decisions(MAIL, "input", strict=False)[0].action == "allow"
    assert send(Gateway(p)).text == "[REDACTED]"
    assert p.decisions(MAIL, "output")[0].action == "block"
    monkeypatch.setattr(
        m,
        "_policy_candidates",
        lambda _: [
            Detection("PERSON", 0, 3, 0.61, "a"),
            Detection("EMAIL", 2, 8, 0.99, "b"),
            Detection("PHONE", 7, 10, 0.6, "c"),
        ],
    )
    p = Policy(m, inbound={"PHONE": Rule("block", 0.6), "PERSON": Rule("redact")})
    (d,) = p.decisions("abcdefghij", "input")
    assert (d.start, d.end, d.types, d.action) == (0, 10, {"PERSON", "EMAIL", "PHONE"}, "block")
    assert (
        Policy(m, inbound={"PHONE": Rule("block", 0.7)}).decisions("abcdefghij", "input")[0].action
        == "mask"
    )


def test_configuration(policy):
    for arg in (float("inf"), float("nan"), -1, 2, False):
        with pytest.raises(ValueError):
            Rule("block", arg)
    with pytest.raises(ValueError):
        Rule("noop")
    with pytest.raises(ValueError):
        Policy(policy.masker, require_ner=True)
    with pytest.raises(ValueError):
        Policy(policy.masker, inbound={"UNKNOWN": Rule("mask")})
    with pytest.raises(ValueError):
        Sessions(ttl=0)
    with pytest.raises(ValueError):
        Access("", "x")
    with pytest.raises(ValueError):
        Access("t", "x", restore="false")
    with pytest.raises(ValueError):
        create_gateway_app(Gateway(policy), {})
    with pytest.raises(ValueError):
        create_gateway_app(Gateway(policy), {"short": FULL})
    with pytest.raises(ValueError):
        create_gateway_app(Gateway(policy), KEYS, rpm=0)


def test_round_trip_scoped_and_one_time(policy):
    g = Gateway(policy)
    sid = g.sessions.create(WRITE)
    other = g.sessions.create(FULL)
    text = "آج صبا اقبال ہسپتال گئیں۔\nआज आदित्य जोशी आए थे।\n" + MAIL + " " + MAIL
    r = send(g, text, WRITE, session_id=sid)
    tokens = TOKEN.findall(r.text)
    assert len(tokens) == 4 and tokens[-2] == tokens[-1]
    assert not any(s in r.text for s in ("صبا", "जोशी", MAIL))
    assert send(g, session_id=sid).text == tokens[-1]
    assert send(g, session_id=other).text != tokens[-1]
    for owner, session in [(WRITE, sid), (OTHER, sid), (PURPOSE, sid), (READ, other)]:
        with pytest.raises(GatewayError):
            g.sessions.restore(session, owner, r.exchange_id, r.text)
    for invalid in [r.text + "!", r.text[:-1], tokens[0]]:
        with pytest.raises(GatewayError):
            g.sessions.restore(sid, READ, r.exchange_id, invalid)
    assert g.sessions.restore(sid, READ, r.exchange_id, r.text) == text
    with pytest.raises(GatewayError):
        g.sessions.restore(sid, READ, r.exchange_id, r.text)
    assert send(g, text, session_id=sid, restore=True).text == text
    with pytest.raises(GatewayError):
        send(g, restore=True)
    with pytest.raises(GatewayError):
        send(g, access=READ, session_id=sid)
    with pytest.raises(GatewayError):
        send(g, access=WRITE, session_id=sid, restore=True)
    with pytest.raises(GatewayError):
        g.sessions.create(READ)
    with pytest.raises(GatewayError):
        g.sessions.delete(sid, READ)
    with pytest.raises(GatewayError):
        g.sessions.delete(sid, OTHER)
    g.sessions.delete(sid, FULL)
    with pytest.raises(GatewayError):
        send(g, session_id=sid)


def test_sdk_requires_explicit_boolean_for_restoration(policy):
    calls = []
    g = Gateway(policy, provider=lambda messages: calls.append(messages))
    sid = g.sessions.create(FULL)
    with pytest.raises(GatewayError, match="invalid_restore"):
        send(g, session_id=sid, restore="false")
    assert not calls


@pytest.mark.parametrize("value", ["nora.example@org", "nora+desk@intra-net", "a\u200bb@office"])
def test_gateway_protects_single_label_mailboxes(policy, value):
    source = f"Contact {value}."
    expected = "Contact [REDACTED]."
    assert Gateway(policy).prepare(FULL, [Message("user", source)])[0].content == expected
    g = Gateway(policy, provider=lambda messages: [source[:4], source[4:]])
    assert send(g, "Reply").text == expected
    strict = Gateway(Policy(policy.masker, outbound={"EMAIL": Rule("block")}))
    with pytest.raises(GatewayError, match="blocked"):
        send(strict, source, session_id=strict.sessions.create(FULL), restore=True)


def test_local_mailbox_preserves_standard_email_and_clean_text(policy):
    ordinary = policy.decisions(MAIL, "input")
    assert len(ordinary) == 1 and ordinary[0].end == len(MAIL)
    assert not policy.decisions("package@1.2.3 and 2@3", "output")
    assert not policy.masker.analyze("nora.example@org")


def test_token_cannot_bypass_output_policy(policy):
    for action in ("block", "redact"):
        g = Gateway(Policy(policy.masker, outbound={"EMAIL": Rule(action)}))
        sid = g.sessions.create(FULL)
        if action == "block":
            with pytest.raises(GatewayError, match="blocked"):
                send(g, session_id=sid, restore=True)
        else:
            assert send(g, session_id=sid, restore=True).text == "[REDACTED]"
    g = Gateway(policy, provider=lambda messages: ["password: " + messages[0].content])
    with pytest.raises(GatewayError, match="blocked"):
        send(g, session_id=g.sessions.create(FULL), restore=True)


def test_detector_failure_and_unsupported_input_never_forward(policy, monkeypatch):
    called = []

    def fail(text):
        raise RuntimeError(MAIL)

    monkeypatch.setattr(policy.masker, "_policy_candidates", fail)
    g = Gateway(policy, provider=lambda messages: called.append(messages))
    with TestClient(create_gateway_app(g, KEYS)) as client:
        response = client.post(CHAT, headers=headers(), json=body())
        assert response.status_code == 503 and MAIL not in response.text
        assert client.post(CHAT, headers=headers(FULL, "bad"), json=body()).status_code == 403
        assert client.post(CHAT + "?flag=1", headers=headers(), json=body()).status_code == 422
    assert called == []


@pytest.mark.parametrize("problem", ["drop", "duplicate", "swap", "history", "alter", "forged"])
def test_preservation_rejects_invalid_sequences_without_issuing(policy, problem):
    rows = [
        Message("assistant", "history@example.org"),
        Message("user", f"{MAIL} other@example.org {MAIL}"),
    ]

    def corrupt(messages):
        first, second, again = TOKEN.findall(messages[-1].content)
        assert first == again and first != second
        wrong = {
            "drop": first + second,
            "duplicate": first + second + first + first,
            "swap": second + first + first,
            "history": messages[-2].content + second + first,
            "alter": first[1:] + second + first,
            "forged": "[[cx_" + "q" * 32 + "]]" + second + first,
        }[problem]
        return [wrong[:6], wrong[6:]]

    g = Gateway(policy, provider=corrupt, sessions=Sessions(max_pending=1))
    sid = g.sessions.create(FULL)
    with pytest.raises(GatewayError) as caught:
        g.complete(FULL, rows, session_id=sid, restore=True, preserve_placeholders=True)
    expected = "reserved_placeholder" if problem == "forged" else "placeholder_mismatch"
    assert caught.value.code == expected
    # The rejected response must not consume the only pending exchange slot.
    g.provider = lambda messages: [messages[-1].content]
    assert (
        g.complete(FULL, rows, session_id=sid, restore=True, preserve_placeholders=True).text
        == rows[-1].content
    )


def test_preservation_handles_changes_around_tokens_and_output_rules(policy):
    def translate(messages):
        assert messages[0].role == "system"
        assert messages[0].content.startswith("Translate. ")
        token = messages[-1].content
        yield "Correo: " + token[:10]
        yield token[10:] + " / new@example.org"

    rows = [Message("system", "Translate."), Message("user", MAIL)]
    for rule, expected in [("mask", MAIL), ("redact", "[REDACTED]")]:
        g = Gateway(Policy(policy.masker, outbound={"EMAIL": Rule(rule)}), provider=translate)
        sid = g.sessions.create(FULL)
        r = g.complete(FULL, rows, session_id=sid, restore=True, preserve_placeholders=True)
        assert r.text == f"Correo: {expected} / [REDACTED]"


def test_preservation_is_opt_in_and_respects_limits(policy):
    seen = []

    def summarize(messages):
        seen.append(messages)
        yield "No contact details."

    g = Gateway(policy, provider=summarize)
    sid = g.sessions.create(FULL)
    with pytest.raises(GatewayError, match="invalid_preservation"):
        send(g, preserve_placeholders=True)
    with pytest.raises(GatewayError, match="invalid_preservation"):
        send(g, session_id=sid, preserve_placeholders="true")
    with pytest.raises(GatewayError, match="invalid_preservation"):
        g.complete(FULL, [Message("tool", MAIL)], session_id=sid, preserve_placeholders=True)
    for rows in (
        [Message("user", MAIL)] * 64,
        [Message("system", "a" * 20000), Message("user", MAIL)],
    ):
        with pytest.raises(GatewayError, match="payload_limit"):
            g.complete(FULL, rows, session_id=sid, preserve_placeholders=True)
    assert not seen
    assert send(g, session_id=sid, restore=True).text == "No contact details."
    assert len(seen[0]) == 1
    with pytest.raises(GatewayError, match="placeholder_mismatch"):
        send(g, session_id=sid, preserve_placeholders=True)
    assert seen[1][0].role == "system" and len(seen) == 2


def test_preservation_http_rejects_incomplete_stream_and_allows_exact_reply(policy):
    g = Gateway(policy, provider=lambda _: ["partial ", "response"])
    with TestClient(create_gateway_app(g, KEYS)) as c:
        sid = c.post("/v1/sessions", headers=headers()).json()["session_id"]
        c.headers.update(headers(FULL, sid))
        request = body(preserve_placeholders=True, stream=True, restore=True)
        bad = c.post(CHAT, json=request)
        assert bad.status_code == 502 and bad.json() == {"error": "placeholder_mismatch"}
        g.provider = lambda messages: [messages[-1].content]
        good = c.post(CHAT, json=request)
        assert good.status_code == 200 and MAIL in good.text
        assert c.post(CHAT, json=body(preserve_placeholders=1)).status_code == 422


def test_simultaneous_redeem(policy):
    g = Gateway(policy)
    sid = g.sessions.create(FULL)
    r = send(g, session_id=sid)

    def consume(_):
        try:
            return g.sessions.restore(sid, FULL, r.exchange_id, r.text)
        except GatewayError:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(consume, range(20))).count(MAIL) == 1


def test_expiry_and_quotas(policy):
    now = [10.0]
    sessions = Sessions(ttl=5, max_sessions=1, max_pending=1, clock=lambda: now[0])
    g = Gateway(policy, sessions=sessions)
    sid = sessions.create(FULL)
    r = send(g, session_id=sid)
    with pytest.raises(GatewayError, match="session_limit"):
        sessions.create(FULL)
    with pytest.raises(GatewayError, match="exchange_limit"):
        send(g, session_id=sid)
    now[0] += 5
    with pytest.raises(GatewayError):
        sessions.restore(sid, FULL, r.exchange_id, r.text)
    assert sessions.create(FULL) != sid
    tiny = Sessions(max_bytes=10)
    with pytest.raises(GatewayError, match="exchange_limit"):
        send(Gateway(policy, sessions=tiny), session_id=tiny.create(FULL))


def test_expiry_while_provider_works(policy):
    now = [5]
    sessions = Sessions(ttl=1, clock=lambda: now[0])

    def delayed(rows):
        now[0] += 2
        yield rows[-1].content

    g = Gateway(policy, sessions=sessions, provider=delayed)
    with pytest.raises(GatewayError):
        send(g, session_id=sessions.create(FULL), restore=True)


def test_tokens_are_not_authority(policy):
    g = Gateway(policy)
    sid = g.sessions.create(FULL)
    old = send(g, session_id=sid)
    for token in [old.text, old.text.upper(), "[[cx_" + "a" * 32 + "]]"]:
        with pytest.raises(GatewayError):
            send(g, token, session_id=sid)
    g.provider = lambda rows: [old.text]
    with pytest.raises(GatewayError):
        send(g, "unrelated", session_id=sid, restore=True)
    assert send(Gateway(policy), "Literal <PERSON_1>").text == "Literal <PERSON_1>"


def test_history_tool_result_and_strict_tenant_policy(policy):
    calls = []

    def record(messages):
        calls.append(messages)
        yield messages[-1].content

    g = Gateway(
        policy,
        provider=record,
        tenants={"beta": Policy(policy.masker, inbound={"EMAIL": Rule("block")})},
    )
    sid = g.sessions.create(FULL)
    rows = [Message(role, MAIL) for role in ("system", "user", "assistant", "tool")]
    assert g.complete(FULL, rows, session_id=sid, restore=True).text == "[REDACTED]"
    assert len(calls[0]) == 4 and all(MAIL not in m.content for m in calls[0])
    assert not TOKEN.search(calls[0][-1].content)
    with pytest.raises(GatewayError):
        g.complete(OTHER, rows)
    with pytest.raises(GatewayError):
        g.complete(FULL, [*rows, Message("user", "password=demo")])
    with pytest.raises(GatewayError):
        g.complete(FULL, [*rows, Message("unknown", "bad")])
    assert len(calls) == 1


def test_http_round_trip_and_delete(policy):
    events = []
    with TestClient(
        create_gateway_app(
            Gateway(policy), KEYS, audit=lambda op, status: events.append((op, status))
        )
    ) as c:
        assert c.get("/ready").json() == {"ready": True}
        assert c.post(CHAT, json=body()).status_code == 401
        assert c.post(CHAT, json=body(), headers=headers(READ)).status_code == 403
        sid = c.post("/v1/sessions", headers=headers(WRITE)).json()["session_id"]
        r = c.post(CHAT, json=body(), headers=headers(WRITE, sid))
        assert r.headers["cache-control"] == "no-store" and MAIL not in r.text
        payload = {
            "exchange_id": r.json()["exchange_id"],
            "text": r.json()["choices"][0]["message"]["content"],
        }
        for key in [OTHER, PURPOSE, WRITE]:
            assert c.post("/v1/restore", json=payload, headers=headers(key, sid)).status_code == 403
        assert c.post("/v1/restore", json=payload, headers=headers(READ, sid)).json() == {
            "text": MAIL
        }
        assert c.post("/v1/restore", json=payload, headers=headers(READ, sid)).status_code == 403
        assert c.delete("/v1/sessions", headers=headers(WRITE, sid)).status_code == 204
        assert c.post(CHAT, json=body(), headers=headers(FULL, sid)).status_code == 403
    assert ("chat", 200) in events
    assert all(x not in str(events) for x in (sid, MAIL, payload["text"]))


@pytest.mark.parametrize(
    "invalid",
    [
        body(unknown=MAIL),
        body(operator="type"),
        body(stream="true"),
        body(model="remote"),
        body(tools=[{"description": MAIL}]),
        body(tenant="beta"),
        body("a" * 20001),
        body([{"type": "text", "text": MAIL}]),
        body(tool_calls=[]),
        body(restore="1"),
        {"messages": []},
        {"messages": [{"role": "user", "content": MAIL, "name": MAIL}]},
        {"messages": [{"role": "user", "content": MAIL}] * 65},
    ],
)
def test_invalid_inputs_never_forward(policy, invalid):
    calls = []
    with TestClient(
        create_gateway_app(Gateway(policy, provider=lambda rows: calls.append(rows)), KEYS)
    ) as c:
        r = c.post(CHAT, json=invalid, headers=headers())
        assert r.status_code == 422 and MAIL not in r.text and not calls


def test_http_limits_and_safe_failures(policy, caplog):
    def broken(messages):
        raise RuntimeError(MAIL)

    with TestClient(create_gateway_app(Gateway(policy, provider=broken), KEYS, rpm=4)) as c:
        c.headers.update(headers())
        assert c.post(CHAT, content="raw").status_code == 415
        assert c.post(CHAT, json=body("x" * 262144)).status_code == 413
        assert (
            c.post(
                CHAT, json={"messages": [{"role": "user", "content": "a" * 18000}] * 4}
            ).status_code
            == 413
        )
        r = c.post(CHAT, json=body())
        assert r.status_code == 502 and MAIL not in r.text and MAIL not in caplog.text
        assert c.post(CHAT, json=body()).status_code == 429


def test_buffer_split_output_and_block(policy):
    g = Gateway(policy, provider=lambda rows: iter(["new user@", "example.org"]))
    with TestClient(create_gateway_app(g, KEYS)) as c:

        def stream():
            return c.post(CHAT, json=body(stream=True), headers=headers())

        r = stream()
        assert r.status_code == 200 and r.text.endswith("data: [DONE]\n\n")
        assert (
            json.loads(r.text.splitlines()[0][6:])["choices"][0]["delta"]["content"]
            == "new [REDACTED]"
        )
        g.provider = lambda rows: ["echo ", "pass", "word: synthetic"]
        r = stream()
        assert r.status_code == 403 and "synthetic" not in r.text and "echo" not in r.text
        for output in [["x" * 20001], [], [{}]]:
            g.provider = lambda rows, output=output: output
            assert stream().status_code == 502


def test_default_app_requires_key(monkeypatch):
    monkeypatch.delenv("CLOAKIX_GATEWAY_KEY", raising=False)
    with pytest.raises(ValueError):
        from_env()
    key = next(iter(KEYS))
    monkeypatch.setenv("CLOAKIX_GATEWAY_KEY", key)
    with TestClient(from_env()) as c:
        assert c.post(CHAT, json=body(), headers=headers()).status_code == 200
        assert c.post("/v1/mask", json={"text": MAIL}, headers=headers()).status_code == 404
