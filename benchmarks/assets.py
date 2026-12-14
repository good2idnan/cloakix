"""Record or verify the pinned inference artifacts without network access."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from benchmarks.external import SNAPSHOTS, snapshot
from cloakix.languages import LANGUAGES


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(2**20), b""):
            sha.update(block)
    return sha.hexdigest()


def inventory():
    artifacts = {}
    for code in ("ar", "en"):
        model = LANGUAGES[code].ner_model
        SNAPSHOTS[code] = (model.model_id, model.revision)
    for name, (model_id, revision) in SNAPSHOTS.items():
        root = snapshot(name)
        files = {}
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if name != "presidio" and (
                "/" in rel or path.name in (".gitattributes", "trainer_state.json", "README.md")
            ):
                continue
            files[rel] = digest(path)
        artifacts[name] = dict(model=model_id, revision=revision, sha256=files)
    return artifacts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    output = Path(__file__).with_name("artifacts.json")
    actual = inventory()
    if args.record:
        output.write_text(json.dumps(actual, indent=2, sort_keys=True) + "\n", encoding="utf8")
    elif actual != json.loads(output.read_text("utf8")):
        raise SystemExit("The cached model assets differ from the frozen inventory.")
    print(f"Checked {len(actual)} local snapshots")
