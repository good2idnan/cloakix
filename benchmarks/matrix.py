"""Repeat the candidate matrix, using fresh processes and pre-provisioned models."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

PROFILES = {
    "rules": "rules",
    "ner": "ner",
    "default": "rules",
    "default-ner": "ner",
    "expanded": "expanded",
    "expanded-ner": "expanded-ner",
    "presidio": "presidio",
    "gliner": "gliner",
    "multi": "multi",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-src", type=Path, required=True)
    parser.add_argument("--multi-python", type=Path, required=True)
    parser.add_argument("--split", choices=["dev", "holdout"], default="dev")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    current = Path(__file__).resolve().parents[1] / "src"
    reference = args.reference_src.resolve()
    if reference == current or not (reference / "cloakix" / "__init__.py").is_file():
        parser.error("Provide a separate src directory containing the reference package")
    if not args.multi_python.is_file():
        parser.error("Provide the Python executable for the separate Multi environment")
    if any(args.output.glob(f"{args.split}-*.json")):
        parser.error("Choose an output directory without previous reports for this split")
    for profile, engine in PROFILES.items():
        source = reference if profile in ("rules", "ner") else current
        python = args.multi_python if profile == "multi" else sys.executable
        output = args.output / f"{args.split}-{profile}.json"
        env = dict(
            os.environ, PYTHONPATH=str(source), HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1"
        )
        subprocess.run(
            [
                str(python),
                "-m",
                "benchmarks.run",
                engine,
                "--split",
                args.split,
                "--output",
                str(output),
            ],
            env=env,
            check=True,
        )


if __name__ == "__main__":
    main()
