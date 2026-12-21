"""Run the CI checks locally. GitHub CI runs only when started by hand.

    python scripts/check.py          # lint, types and the default tests
    python scripts/check.py --ner    # also the model tests (downloads ~870 MB once)

Run it before every push with the hook in .githooks:

    git config core.hooksPath .githooks
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECURITY = (
    "src/cloakix/gateway",
    "src/cloakix/api/gateway.py",
    "src/cloakix/documents",
    "src/cloakix/playground",
)
MODULES = (
    ("ruff", "check", "."),
    ("ruff", "check", "--select", "S", *SECURITY),
    ("ruff", "format", "--check", "."),
    ("mypy",),
    ("pytest", "-q"),
)
SCRIPTS = ("app.js", "documents.js")


def main(argv: list[str]) -> int:
    steps = [(" ".join(m), [sys.executable, "-m", *m]) for m in MODULES]
    if "--ner" in argv:
        steps.append(("pytest -q -m ner", [sys.executable, "-m", "pytest", "-q", "-m", "ner"]))
    node = shutil.which("node")
    for name in SCRIPTS if node else ():
        script = f"src/cloakix/playground/static/{name}"
        steps.append((f"node --check {name}", [str(node), "--check", script]))
    failed = []
    for label, command in steps:
        print(f"\n== {label}", flush=True)
        if subprocess.run(command, cwd=ROOT, check=False).returncode:
            failed.append(label)
    if not node:
        print("\nnode not found: skipped the playground script check")
    if failed:
        print("\nFailed: " + ", ".join(failed), file=sys.stderr)
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
