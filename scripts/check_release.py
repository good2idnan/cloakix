"""Offline release rehearsal. Run with Python 3.12+, hatchling, cryptography and uv."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tarfile
import tempfile
import venv
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]

SMOKE = """
import sys
from importlib.resources import files
from pathlib import Path
from cloakix import __version__, Masker
from cloakix.documents import mask_file
from cloakix.documents.batch import mask_directory
if __version__ != sys.argv[1]:
    raise RuntimeError("unexpected installed version")
package = files("cloakix")
for name in ("index.html", "styles.css", "app.js", "documents.js", "mark.svg"):
    if not (package / "playground" / "static" / name).is_file():
        raise RuntimeError("missing playground asset")
if "example.org" in Masker(ner=False).mask("Email nora@example.org").text:
    raise RuntimeError("core masking failed")
Path("sample.txt").write_text("Email nora@example.org", encoding="utf8")
mask_file("sample.txt", "result.txt")
if Path("result.txt").read_text(encoding="utf8") != "Email [REDACTED]":
    raise RuntimeError("file masking failed")
"""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inventory(wheel: Path) -> dict[str, str]:
    with ZipFile(wheel) as archive:
        return {name: digest(archive.read(name)) for name in sorted(archive.namelist())}


def build(source: Path, output: Path, target: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "hatchling", "build", "-t", target, "-d", str(output)],
        cwd=source,
        check=True,
    )


def install(index: Path, work: Path, version: str, expected: str) -> None:
    venv.EnvBuilder().create(work)
    executable = work / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    pinned = work / "requirements.txt"
    pinned.write_text(f"cloakix=={version} --hash=sha256:{expected}\n", encoding="utf8")
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--no-cache",
            "--no-index",
            "--find-links",
            index.as_uri(),
            "--python",
            str(executable),
            "--require-hashes",
            "-r",
            str(pinned),
        ],
        cwd=work,
        check=True,
    )
    subprocess.run([str(executable), "-I", "-c", SMOKE, version], cwd=work, check=True)


def main() -> None:
    if sys.version_info < (3, 12):
        raise SystemExit("Use Python 3.12+ for the release rehearsal")
    destination = ROOT / "dist" / "rehearsal"
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as folder:
        temp = Path(folder)
        stage, rebuilt = temp / "stage", temp / "rebuilt"
        build(ROOT, stage, "wheel")
        build(ROOT, stage, "sdist")
        (wheel,) = stage.glob("*.whl")
        (sdist,) = stage.glob("*.tar.gz")
        key = Ed25519PrivateKey.generate()
        hashes = {p.name: digest(p.read_bytes()) for p in (wheel, sdist)}
        signature = key.sign(json.dumps(hashes, sort_keys=True).encode())
        # Re-read the staged files before unpacking or installing either artifact.
        staged = {p.name: digest(p.read_bytes()) for p in stage.iterdir() if p.is_file()}
        key.public_key().verify(signature, json.dumps(staged, sort_keys=True).encode())
        with tarfile.open(sdist) as archive:
            archive.extractall(temp / "source", filter="data")
        (source,) = (temp / "source").iterdir()
        build(source, rebuilt, "wheel")
        (copy,) = rebuilt.glob("*.whl")
        manifest = inventory(wheel)
        if inventory(copy) != manifest:
            raise RuntimeError("source and checkout wheels have different contents")
        with ZipFile(wheel) as archive:
            (metadata,) = [n for n in manifest if n.endswith(".dist-info/METADATA")]
            info = BytesParser().parsebytes(archive.read(metadata))
        version = info["Version"]
        if not info["License-Expression"] or not info.get_all("License-File"):
            raise RuntimeError("missing license metadata")
        for filename in info.get_all("License-File"):
            if not any(n.endswith(".dist-info/licenses/" + filename) for n in manifest):
                raise RuntimeError("missing license file")
        install(stage, temp / "direct-env", version, hashes[wheel.name])
        install(rebuilt, temp / "source-env", version, digest(copy.read_bytes()))
        report = {
            "name": info["Name"],
            "version": version,
            "license": info["License-Expression"],
            "license_files": info.get_all("License-File"),
            "requirements": info.get_all("Requires-Dist", []),
            "wheel_files_sha256": manifest,
            "artifacts_sha256": hashes,
            "rehearsal_only": {
                "ephemeral_ed25519_public_key": key.public_key().public_bytes_raw().hex(),
                "signature_of_sorted_json_hashes": signature.hex(),
            },
        }
        for artifact in (wheel, sdist):
            (destination / artifact.name).write_bytes(artifact.read_bytes())
        (destination / "inventory.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        print(f"Offline install checks passed for {version}. Local rehearsal in {destination}")


if __name__ == "__main__":
    main()
