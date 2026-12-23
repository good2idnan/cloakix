"""Local playground has no remote engine and persists no submissions."""

import base64
import io
import json

import pytest
from fastapi.testclient import TestClient

from cloakix.playground import create_app


@pytest.fixture
def client():
    with TestClient(create_app(), base_url="http://127.0.0.1:8077") as browser:
        yield browser


def test_assets_and_local_controls(client):
    home = client.get("/")
    assert home.status_code == 200 and "Masking playground" in home.text
    assert "default-src 'self'" in home.headers["content-security-policy"]
    script = client.get("/static/app.js").text
    assert "localStorage" not in script and "innerHTML" not in script
    assert client.get("/static/mark.svg").status_code == 200
    assert client.get("/static/styles.css").status_code == 200
    assert "Drop files here" in home.text
    script = client.get("/static/documents.js").text
    assert "localStorage" not in script and "innerHTML" not in script
    assert client.get("/", headers={"host": "untrusted.invalid"}).status_code == 400
    assert client.get("/?key=example").status_code == 403
    assert (
        client.post(
            "/api/mask", json={"text": "test"}, headers={"Origin": "https://untrusted.invalid"}
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "sample,kind",
    [
        ("Email nora@example.org", "EMAIL"),
        ("میرا نام علی ہے۔", "PERSON"),
        ("Mera naam Fatima Noor hai.", "PERSON"),
        ("मेरा नाम विवेक शर्मा है।", "PERSON"),
        ("Ich heiße Jürgen Groß.", "PERSON"),
        ("Je m'appelle Marie-Claire D'Aubigné.", "PERSON"),
        ("Me llamo Sofía del Campo López.", "PERSON"),
        ("المريض أحمد محمد يحتاج موعدا.", "PERSON"),
    ],
)
def test_local_samples(client, sample, kind):
    r = client.post("/api/mask", json={"text": sample, "operator": "tag"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json()["counts"] == {kind: 1}
    assert f"<{kind}_1>" in r.json()["masked_text"]
    assert sample not in r.text and "set-cookie" not in r.headers


def test_block_and_unsupported_settings(client, caplog):
    marker = "private-synthetic"
    for data, code in [
        ({"text": "password: " + marker}, 403),
        ({"text": marker, "rest_url": "https://example.org"}, 422),
        ({"text": marker * 2000}, 422),
    ]:
        r = client.post("/api/mask", json=data)
        assert r.status_code == code and marker not in r.text + caplog.text


HEADERS = {
    "Origin": "http://127.0.0.1:8077",
    "Content-Type": "application/octet-stream",
    "X-Cloakix-Format": "txt",
}


@pytest.mark.parametrize(
    "kind,data",
    [
        ("txt", "Email contact@example.org\r\n"),
        ("csv", "notes,key\r\ncontact@example.org,20\r\n"),
        ("json", '{"mail":"contact@example.org","id":3}'),
        ("jsonl", '{"mail":"contact@example.org"}\n'),
    ],
)
def test_file_preview_and_download(client, kind, data):
    r = client.post(
        "/api/document", headers={**HEADERS, "X-Cloakix-Format": kind}, content=data.encode()
    )
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["original"] == data and d["replacements"] == 1
    assert d["masked"] == data.replace("contact@example.org", "[REDACTED]")
    assert base64.b64decode(d["content"]).decode() == d["masked"]
    assert not d["truncated"]


def test_document_limits_and_no_error_echo(client, monkeypatch, caplog):
    from cloakix.playground import documents

    private = b"password: private-example"
    for override, status in [
        ({"Origin": "https://remote.invalid"}, 403),
        ({"Origin": ""}, 403),
        ({"Content-Type": "text/plain"}, 415),
        ({"X-Cloakix-Format": "../txt"}, 422),
        ({"X-Cloakix-OCR": "-x"}, 422),
        ({"X-Cloakix-Format": "json"}, 422),
        ({}, 403),
    ]:
        r = client.post("/api/document", headers={**HEADERS, **override}, content=private)
        assert r.status_code == status
        assert not r.content or (set(r.json()) == {"error", "message"} and r.json()["message"])
        assert "private-example" not in r.text + caplog.text
    monkeypatch.setattr(documents, "_LIMIT", 10)
    assert client.post("/api/document", headers=HEADERS, content=private).status_code == 413


def test_truncated_preview_is_not_a_truncated_download(client):
    r = client.post(
        "/api/document", headers=HEADERS, content=b"hello\n" * 3000 + b"nora@example.org"
    )
    data = r.json()
    assert data["truncated"] and len(data["original"]) == 12000
    assert base64.b64decode(data["content"]).endswith(b"[REDACTED]")


def submit_document(client, data, kind="txt", **options):
    headers = {**HEADERS, "X-Cloakix-Format": kind, "X-Cloakix-Settings": json.dumps(options)}
    return client.post("/api/document", headers=headers, content=data)


def test_profiles_and_choices(client):
    info = client.get("/api/detection").json()
    assert info["profiles"]["auto"] == ["ar", "en", "mul"]
    assert info["profiles"]["ar-en"] == ["ar", "en"]
    assert info["profiles"]["ur-Latn"] == ["mul"]
    assert len(info["categories"]) == 20
    assert all(set(model) == {"name", "state"} for model in info["models"].values())


@pytest.mark.parametrize(
    "options",
    [
        {"language": "unknown"},
        {"mode": "remote"},
        {"categories": []},
        {"categories": ["EMAIL", "EMAIL"]},
        {"categories": ["fake"]},
        {"operator": "mask"},
    ],
)
def test_invalid_selection(client, options):
    for response in [
        client.post("/api/mask", json={"text": "private-example", **options}),
        submit_document(client, b"private-example", **options),
    ]:
        assert response.status_code == 422 and "private-example" not in response.text


def test_category_counts_and_filtering(client):
    text = "Email nora@example.org or call +971 50 123 4567 on 12/03/2026."
    options = {
        "categories": ["EMAIL", "DATE"],
        "operator": "type",
        "language": "en",
        "mode": "rules",
    }
    data = client.post("/api/mask", json={"text": text, **options}).json()
    doc = submit_document(client, text.encode(), **options).json()
    assert (
        data["masked_text"] == doc["masked"] == "Email <EMAIL> or call +971 50 123 4567 on <DATE>."
    )
    assert data["counts"] == doc["counts"] == {"EMAIL": 1, "DATE": 1}
    assert doc["replacements"] == 2
    assert data["kept"] == doc["kept"] == {"PHONE": 1}
    secret = "password: private-example"
    assert client.post("/api/mask", json={"text": secret, **options}).status_code == 403
    assert submit_document(client, secret.encode(), **options).status_code == 403


def test_numbering_is_local_to_each_file(client):
    data = submit_document(
        client, b"one@example.org\ntwo@example.org\none@example.org", operator="tag"
    ).json()
    assert data["masked"] == "<EMAIL_1>\n<EMAIL_2>\n<EMAIL_1>"
    assert data["counts"] == {"EMAIL": 3}
    assert (
        submit_document(client, b"two@example.org", operator="tag").json()["masked"] == "<EMAIL_1>"
    )


def test_split_word_runs_and_type_labels(client):
    docx = pytest.importorskip("docx")
    word = docx.Document()
    p = word.add_paragraph()
    p.add_run("nora@").bold = True
    p.add_run("example.org")
    stream = io.BytesIO()
    word.save(stream)
    data = submit_document(client, stream.getvalue(), "docx", operator="type").json()
    output = docx.Document(io.BytesIO(base64.b64decode(data["content"])))
    assert output.paragraphs[0].text == "<EMAIL>"
    assert output.paragraphs[0].runs[0].bold
    assert data["counts"] == {"EMAIL": 1}


def test_local_model_failure_is_not_a_rules_fallback(client, monkeypatch):
    from types import SimpleNamespace

    from cloakix.playground import detection

    attempts = []

    def fail(*, local_only):
        attempts.append(local_only)
        raise OSError("private-example")

    model = SimpleNamespace(spec=SimpleNamespace(language="en"), load=fail)
    make = detection._masker
    monkeypatch.setattr(
        detection,
        "_masker",
        lambda lang, hybrid: SimpleNamespace(_ner=[model]) if hybrid else make(lang, False),
    )
    options = {"mode": "hybrid", "language": "en"}
    for response in [
        client.post("/api/mask", json={"text": "private-example", **options}),
        submit_document(client, b"private-example", **options),
    ]:
        assert response.status_code == 503 and response.json()["error"] == "model_unavailable"
        assert "private-example" not in response.text
    assert attempts == [True, True]
    assert client.get("/api/detection").json()["models"]["en"]["state"] == "failed"
    assert (
        submit_document(client, b"nora@example.org", mode="rules").json()["masked"] == "[REDACTED]"
    )


@pytest.mark.ner
def test_cached_hybrid_profiles(client):
    models = client.get("/api/detection").json()["models"]
    if any(m["state"] != "cached" for m in models.values()):
        pytest.skip("Requires all three pinned local snapshots")
    for lang, text in [
        ("en", "John Smith visited London yesterday."),
        ("ar", "محمد العتيبي زار الرياض"),
        ("ur-Latn", "Mera naam Fatima Noor hai."),
    ]:
        options = {"language": lang, "mode": "hybrid", "operator": "tag"}
        data = client.post("/api/mask", json={"text": text, **options}).json()
        doc = submit_document(client, text.encode(), **options).json()
        assert "<PERSON_1>" in data["masked_text"] == doc["masked"]
        assert doc["counts"] == data["counts"]
    assert all(
        m["state"] == "loaded" for m in client.get("/api/detection").json()["models"].values()
    )
