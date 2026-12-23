import json
import sys

import pytest

from cloakix.cli import main


def test_cli_mask(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["mask", "--no-ner", "جوالي 0551234567"]) == 0
    assert capsys.readouterr().out.strip() == "جوالي <PHONE_1>"


def test_cli_mask_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["mask", "--no-ner", "--json", "mail a@b.com"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["masked_text"] == "mail <EMAIL_1>"


def test_cli_entities(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["entities"]) == 0
    assert "NATIONAL_ID" in capsys.readouterr().out


def test_download_missing_ner(monkeypatch, capsys):
    from cloakix import masker

    monkeypatch.setattr(masker.importlib.util, "find_spec", lambda _: None)
    assert main(["download-models"]) == 1
    err = capsys.readouterr().err
    assert "Python 3.11" in err and "cloakix[ner]" in err


def test_file_missing_ner(tmp_path, monkeypatch, capsys):
    from cloakix import masker

    monkeypatch.setattr(masker.importlib.util, "find_spec", lambda _: None)
    source, target = tmp_path / "notes.txt", tmp_path / "masked.txt"
    source.write_text("Sara Ahmed joined", encoding="utf8")
    assert main(["file", str(source), str(target), "--ner"]) == 1
    assert "cloakix[ner]" in capsys.readouterr().err
    assert not target.exists()


@pytest.mark.parametrize(
    ("name", "module"),
    [
        ("visits.xlsx", "office"),
        ("notes.docx", "office"),
        pytest.param(
            "letter.pdf",
            "pdf",
            marks=pytest.mark.skipif(sys.version_info < (3, 11), reason="PDF needs Python 3.11"),
        ),
    ],
)
def test_missing_file_packages_name_the_install_command(
    name, module, tmp_path, monkeypatch, capsys
):
    monkeypatch.setitem(sys.modules, f"cloakix.documents.{module}", None)
    source, target = tmp_path / "in", tmp_path / "out"
    source.mkdir()
    (source / name).write_bytes(b"synthetic")
    assert main(["file", str(source / name), str(tmp_path / name)]) == 1
    assert 'pip install "cloakix[office,pdf]"' in capsys.readouterr().err
    assert main(["batch", str(source), str(target), "--workers", "1"]) == 1
    out, err = capsys.readouterr()
    assert json.loads(out)["failures"] == {f"install_{module}": 1}
    assert 'pip install "cloakix[office,pdf]"' in err
    assert not (tmp_path / name).exists() and not list(target.iterdir())


def test_serve_refuses_network_hosts_without_a_key(monkeypatch, capsys):
    monkeypatch.delenv("CLOAKIX_API_KEY", raising=False)
    assert main(["serve", "--host", "0.0.0.0"]) == 2
    assert "CLOAKIX_API_KEY" in capsys.readouterr().err


def test_serve_starts_on_loopback_with_a_key_or_an_explicit_opt_out(monkeypatch):
    uvicorn = pytest.importorskip("uvicorn")
    started = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: started.append(kwargs["host"]))
    monkeypatch.delenv("CLOAKIX_API_KEY", raising=False)
    assert main(["serve"]) == 0
    assert main(["serve", "--host", "::1"]) == 0
    assert main(["serve", "--host", "0.0.0.0", "--allow-no-key"]) == 0
    monkeypatch.setenv("CLOAKIX_API_KEY", "s3cret")
    assert main(["serve", "--host", "0.0.0.0"]) == 0
    assert started == ["127.0.0.1", "::1", "0.0.0.0", "0.0.0.0"]


def test_batch_rules_only_by_default(tmp_path, capsys):
    source, target = tmp_path / "in", tmp_path / "out"
    source.mkdir()
    (source / "notes.json").write_text('{"note": "mail a@b.com"}', encoding="utf8")
    assert main(["batch", str(source), str(target), "--workers", "1"]) == 0
    masked = json.loads((target / "notes.json").read_text(encoding="utf8"))
    assert masked == {"note": "mail [REDACTED]"}


@pytest.mark.ner
def test_batch_ner_masks_names_without_titles(tmp_path, capsys):
    source, target = tmp_path / "in", tmp_path / "out"
    source.mkdir()
    (source / "notes.json").write_text('{"patient": "Sara Ahmed"}', encoding="utf8")
    assert main(["batch", str(source), str(target), "--ner", "--workers", "1"]) == 0
    assert "Sara" not in (target / "notes.json").read_text(encoding="utf8")
