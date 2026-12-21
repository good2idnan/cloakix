from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from cloakix import Masker
from cloakix.api.app import create_app


@pytest.fixture()
def client(masker: Masker) -> Iterator[TestClient]:
    with TestClient(create_app(masker)) as c:
        yield c


def test_health(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"


def test_mask(client: TestClient) -> None:
    text = "اسمي أحمد، جوالي 0551234567"
    body = client.post("/v1/mask", json={"text": text}).json()
    assert body["masked_text"] == "اسمي <PERSON_1>، جوالي <PHONE_1>"
    phone = body["entities"][1]
    assert phone["type"] == "PHONE"
    assert text[phone["start"] : phone["end"]] == "0551234567"
    assert "0551234567" not in str(body)  # original values are never returned


def test_mask_with_operator_and_known(client: TestClient) -> None:
    body = client.post(
        "/v1/mask",
        json={
            "text": "call 0551234567, Salman",
            "operator": "type",
            "known": {"PERSON": ["Salman"]},
        },
    ).json()
    assert body["masked_text"] == "call <PHONE>, <PERSON>"


def test_batch(client: TestClient) -> None:
    body = client.post("/v1/mask/batch", json={"texts": ["call 0551234567", "hello"]}).json()
    assert [r["masked_text"] for r in body["results"]] == ["call <PHONE_1>", "hello"]


def test_analyze(client: TestClient) -> None:
    body = client.post("/v1/analyze", json={"text": "mail a@b.com"}).json()
    assert [e["type"] for e in body["entities"]] == ["EMAIL"]


def test_entities(client: TestClient) -> None:
    names = {e["name"] for e in client.get("/v1/entities").json()}
    assert {"PERSON", "PHONE", "MRN", "NATIONAL_ID"} <= names


def test_api_key(masker: Masker, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOAKIX_API_KEY", "s3cret")
    with TestClient(create_app(masker)) as c:
        assert c.post("/v1/mask", json={"text": "x"}).status_code == 401
        ok = c.post("/v1/mask", json={"text": "x"}, headers={"X-API-Key": "s3cret"})
        assert ok.status_code == 200


def test_text_too_long(masker: Masker, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOAKIX_MAX_TEXT_LENGTH", "10")
    with TestClient(create_app(masker)) as c:
        assert c.post("/v1/mask", json={"text": "x" * 11}).status_code == 422


def test_validation_errors_never_echo_the_text(client: TestClient) -> None:
    secret = "سلمان الدوسري 0551234567 " * 1000  # longer than the 20,000-character limit
    response = client.post("/v1/mask", json={"text": secret})
    assert response.status_code == 422
    assert "0551234567" not in response.text
    assert "سلمان" not in response.text
    assert response.json()["detail"][0]["loc"] == ["body", "text"]


def test_known_values_are_limited(client: TestClient) -> None:
    too_many = {"PERSON": [f"name {i}" for i in range(201)]}
    response = client.post("/v1/mask", json={"text": "x", "known": too_many})
    assert response.status_code == 422
    assert "name 7" not in response.text
    too_long = {"PERSON": ["x" * 201]}
    assert client.post("/v1/mask", json={"text": "x", "known": too_long}).status_code == 422


def test_known_values_must_use_real_identifier_types(client: TestClient) -> None:
    response = client.post("/v1/mask", json={"text": "x", "known": {"FOO": ["bar"]}})
    assert response.status_code == 422
    assert "FOO" in response.json()["detail"][0]["msg"]


def test_non_ascii_api_key_is_rejected_cleanly(
    masker: Masker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLOAKIX_API_KEY", "s3cret")
    with TestClient(create_app(masker)) as c:
        # Sent as raw bytes, as a client could; the server decodes them to non-ASCII text.
        headers = {"X-API-Key": "sécret".encode("latin-1")}
        response = c.post("/v1/mask", json={"text": "x"}, headers=headers)
        assert response.status_code == 401


def test_batch_total_size_is_limited(client: TestClient) -> None:
    texts = ["x" * 20_000] * 6  # 120,000 characters > 100,000
    response = client.post("/v1/mask/batch", json={"texts": texts})
    assert response.status_code == 422


def test_key_is_checked_before_the_body_is_read(
    masker: Masker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLOAKIX_API_KEY", "s3cret")
    with TestClient(create_app(masker)) as c:
        broken = c.post(
            "/v1/mask", content=b"{not json", headers={"Content-Type": "application/json"}
        )
        assert broken.status_code == 401
        assert c.post("/v1/not-a-route").status_code == 401
        twice = [("X-API-Key", "s3cret"), ("X-API-Key", "s3cret")]
        assert c.post("/v1/mask", json={"text": "x"}, headers=twice).status_code == 401
        assert c.get("/health").status_code == 200
        assert c.get("/v1/entities").status_code == 200


def test_oversized_bodies_are_refused(masker: Masker, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOAKIX_MAX_BATCH_CHARS", "1000")
    monkeypatch.setenv("CLOAKIX_MAX_TEXT_LENGTH", "100")
    monkeypatch.setenv("CLOAKIX_MAX_KNOWN_VALUES", "1")
    big = b'{"text": "' + b"x" * 100_000 + b'"}'
    json_type = {"Content-Type": "application/json"}
    with TestClient(create_app(masker)) as c:
        declared = c.post("/v1/mask", content=big, headers=json_type)
        assert declared.status_code == 413
        assert "x" * 50 not in declared.text

        def chunks() -> Iterator[bytes]:
            yield from (big[i : i + 4096] for i in range(0, len(big), 4096))

        assert c.post("/v1/mask", content=chunks(), headers=json_type).status_code == 413


def test_largest_valid_batch_fits_the_body_limit(client: TestClient) -> None:
    import json

    # 100,000 characters that JSON escapes to 12 bytes each.
    body = json.dumps({"texts": ["\U0001f600" * 20_000] * 5}).encode()
    response = client.post(
        "/v1/mask/batch", content=body, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 200
