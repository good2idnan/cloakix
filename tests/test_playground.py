"""Local playground has no remote engine and persists no submissions."""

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
