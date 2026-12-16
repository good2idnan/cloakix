"""Arabic person-name detection on synthetic hospital feedback, per recognizer.

Run from the repository root:

    python -m benchmarks.names_ar --rules            # rules only, no model download
    python -m benchmarks.names_ar                    # rules and NER models
    python -m benchmarks.names_ar --json out.json    # also write the numbers

A prediction is right when it lies inside a labeled name, so a first name alone counts.
A prediction outside every name is wrong: it would replace an ordinary word or part of
an organization name. A name is hidden when every letter is masked in the final output,
partial when some letters stay and missed when none are masked. The masker runs like a
typical caller: ``keep=["LOCATION", "ORGANIZATION"]``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from cloakix import Masker

ROOT = Path(__file__).parent / "datasets" / "names-ar-v1"
TAG = re.compile(r"\[([A-Z_]+):([^\[\]]+)\]")
NAMES = frozenset(["PERSON", "PUBLIC_FIGURE"])


def parse(sample: str) -> tuple[str, list[tuple[str, int, int]]]:
    text, spans, last = "", [], 0
    for match in TAG.finditer(sample):
        kind, value = match.groups()
        text += sample[last : match.start()]
        spans.append((kind, len(text), len(text) + len(value)))
        text += value
        last = match.end()
    return text + sample[last:], spans


def cases() -> list[dict]:
    raw = (ROOT / "cases.jsonl").read_text("utf8")
    digest = json.loads((ROOT / "manifest.json").read_text("utf8"))["sha256_utf8_lf"]
    if hashlib.sha256(raw.encode()).hexdigest() != digest:
        raise ValueError("Dataset changed. Version it and update the manifest first.")
    return [json.loads(line) for line in raw.splitlines()]


def evaluate(masker: Masker) -> dict:
    per = defaultdict(Counter)
    found: dict[str, set] = defaultdict(set)
    totals = Counter()
    for i, case in enumerate(cases()):
        text, gold = parse(case["sample"])
        names = [(s, e) for kind, s, e in gold if kind in NAMES]
        totals["names"] += len(names)
        totals["sentences"] += 1
        for d in masker._policy_candidates(text):
            if d.type not in NAMES or d.score < masker.score_threshold:
                continue
            hit = next((j for j, (s, e) in enumerate(names) if s <= d.start and d.end <= e), None)
            per[d.recognizer]["predicted"] += 1
            if hit is None:
                per[d.recognizer]["wrong"] += 1
            else:
                per[d.recognizer]["right"] += 1
                found[d.recognizer].add((i, hit))
        masked = [False] * len(text)
        for ent in masker.analyze(text):
            if ent.type not in NAMES:
                continue
            masked[ent.start : ent.end] = [True] * (ent.end - ent.start)
            if not any(s <= ent.start and ent.end <= e for s, e in names):
                totals["wrongly masked"] += 1
        for s, e in names:
            letters = [masked[k] for k in range(s, e) if not text[k].isspace()]
            totals["hidden" if all(letters) else "partial" if any(letters) else "missed"] += 1
    recognizers = {
        name: {
            "predicted": c["predicted"],
            "right": c["right"],
            "wrong": c["wrong"],
            "precision": round(c["right"] / c["predicted"], 3) if c["predicted"] else None,
            "names found": len(found[name]),
            "recall": round(len(found[name]) / totals["names"], 3),
        }
        for name, c in sorted(per.items())
    }
    return {"totals": dict(totals), "recognizers": recognizers}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rules", action="store_true", help="rules only (ner=False)")
    parser.add_argument("--json", type=Path, help="write the results to this file")
    args = parser.parse_args()
    masker = Masker(ner=False if args.rules else None, keep=["LOCATION", "ORGANIZATION"])
    result = evaluate(masker)
    t = result["totals"]
    print(f"{t['sentences']} sentences, {t['names']} names")
    print(
        f"hidden {t.get('hidden', 0)}, partial {t.get('partial', 0)}, missed {t.get('missed', 0)}"
    )
    print(f"words or organization parts wrongly masked: {t.get('wrongly masked', 0)}")
    print("| Recognizer | Predicted | Right | Wrong | Precision | Names found | Recall |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for name, r in result["recognizers"].items():
        print(
            f"| `{name}` | {r['predicted']} | {r['right']} | {r['wrong']} | {r['precision']} "
            f"| {r['names found']} | {r['recall']} |"
        )
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    main()
