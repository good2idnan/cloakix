import json
from threading import Event, Lock
from time import sleep

import pytest

from cloakix.cli import main
from cloakix.documents import DocumentError, batch


def test_parallel_masking_has_bounded_work_and_private_results(tmp_path, monkeypatch):
    src, dst = tmp_path / "input", tmp_path / "masked"
    src.mkdir()
    for i in range(8):
        (src / f"test{i}.txt").write_text("secret@example.org")
    (src / "invalid.json").write_text("{")
    (src / "skip.exe").write_text("skip")
    original = batch.mask_file
    lock = Lock()
    active = peak = 0

    def measured(*args, **kw):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            sleep(0.01)
            return original(*args, **kw)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(batch, "mask_file", measured)
    result = batch.mask_directory(src, dst, workers=2)
    assert 1 <= peak <= 2
    assert result.completed == result.records == result.replacements == 8
    assert result.skipped == 1 and result.failures == {"invalid_document": 1}
    assert "secret" not in str(result) and "test0" not in str(result)
    assert all(p.read_text() == "[REDACTED]" for p in dst.iterdir())


def test_batch_retry_cancel_and_no_overwrite(tmp_path, monkeypatch):
    src, dst = tmp_path / "input", tmp_path / "masked"
    src.mkdir()
    (src / "one.txt").write_text("secret@example.org")
    original = batch.mask_file
    attempts = []

    def transient(*args, **kw):
        attempts.append(1)
        if len(attempts) == 1:
            raise DocumentError("file_io")
        return original(*args, **kw)

    monkeypatch.setattr(batch, "mask_file", transient)
    result = batch.mask_directory(src, dst)
    assert result.completed == 1 and result.retries == 1
    repeat = batch.mask_directory(src, dst)
    assert repeat.failures == {"output_exists": 1} and repeat.retries == 0
    cancel = Event()
    cancel.set()
    assert batch.mask_directory(src, dst, cancel=cancel).cancelled and len(attempts) == 3
    with pytest.raises(DocumentError):
        batch.mask_directory(src, src)
    with pytest.raises(DocumentError):
        batch.mask_directory(src, dst, workers=0)


def test_batch_cli(tmp_path, capsys):
    src, dst = tmp_path / "input", tmp_path / "masked"
    src.mkdir()
    (src / "visits.csv").write_text("notes,id\nhello,private\n")
    assert main(["batch", str(src), str(dst), "--redact", "id"]) == 0
    assert json.loads(capsys.readouterr().out)["completed"] == 1
    assert (dst / "visits.csv").read_text() == "notes,id\nhello,[REDACTED]\n"
