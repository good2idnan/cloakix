"""Smoke-test the release image from inside its isolated network namespace."""

import bz2
import ctypes
import json
import lzma
import os
import secrets
import shutil
import subprocess
import sysconfig
import time
from importlib.util import find_spec
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"
KEY = secrets.token_hex(16)


def check_service(server: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError("The service exited during startup")
        try:
            with urlopen(BASE + "/health", timeout=3) as response:
                assert json.load(response)["status"] == "ok"
            break
        except URLError:
            time.sleep(1)
    else:
        raise TimeoutError("Health check did not pass")

    for sample, expected in [
        ("My name is Daniel Brooks.", "My name is <PERSON_1>."),
        ("المريض أحمد محمد يحتاج موعدا.", "المريض <PERSON_1> يحتاج موعدا."),
        ("Email nora@example.org", "Email <EMAIL_1>"),
    ]:
        request = Request(
            BASE + "/v1/mask",
            data=json.dumps({"text": sample}).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=10):
                raise AssertionError("Unauthenticated masking succeeded")
        except HTTPError as error:
            assert error.code == 401
        request.add_header("X-API-Key", KEY)
        with urlopen(request, timeout=30) as response:
            assert json.load(response)["masked_text"] == expected


def main() -> None:
    assert os.getuid() != 0
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    for tool in ("sh", "apt", "dpkg", "pip", "mount"):
        assert shutil.which(tool) is None
    for extension in ("_sqlite3", "_curses", "readline", "_uuid", "_tkinter"):
        assert find_spec(extension) is None, extension
    for package in ("libbz2-1.0", "libffi8", "liblzma5"):
        assert (Path("/var/lib/dpkg/status.d") / package).is_file()
        assert (Path("/usr/share/doc") / package / "copyright").is_file()
    # Catch missing shared libraries even in standard modules the API rarely uses.
    extensions = list(Path(sysconfig.get_config_var("DESTSHARED")).glob("*.so"))
    assert extensions
    for module in extensions:
        ctypes.CDLL(str(module))
    for codec in (bz2, lzma):
        assert codec.decompress(codec.compress(b"check")) == b"check"

    server = subprocess.Popen(
        ["cloakix", "serve", "--host", "0.0.0.0", "--port", "8000"],
        env={**os.environ, "CLOAKIX_API_KEY": KEY, "CLOAKIX_NER": "true"},
    )
    try:
        check_service(server)
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
    print("Offline image checks passed")


if __name__ == "__main__":
    main()
