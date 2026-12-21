import json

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
