"""Compare rules and shared NER on the six-language synthetic pilot."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import time
from importlib import metadata
from pathlib import Path
from statistics import median
from unittest.mock import patch

from benchmarks.metrics import parse, score
from benchmarks.run import fingerprint, peak_mib
from cloakix import Masker, RecognizerPack
from cloakix.ner import multilingual
from cloakix.ner.spec import NerModelSpec
from cloakix.recognizers.base import Recognizer

ROOT = Path(__file__).parent / "datasets" / "languages-v1"
PACKS = ("ur", "ur-Latn", "hi", "fr", "de", "es")
CANDIDATES = {
    "shared": multilingual.MODEL,
    "wikiann": NerModelSpec(
        "mul",
        "Davlan/xlm-roberta-base-wikiann-ner",
        "642b9a14e71df124c43c67e47703a91341576dfb",
        multilingual.MODEL.label_map,
    ),
    "deberta": NerModelSpec(
        "mul",
        "Rishabh157/unified-multilingual-ner-mdeberta",
        "ab34e9d8266c2193c5b6a1ba89800bda583e2b87",
        {
            **multilingual.MODEL.label_map,
            **dict.fromkeys(
                (
                    "OtherPER",
                    "Artist",
                    "Athlete",
                    "Cleric",
                    "Scientist",
                    "Politician",
                    "SportsManager",
                ),
                "PERSON",
            ),
            "HumanSettlement": "LOCATION",
            "OtherLOC": "LOCATION",
        },
    ),
}


def cases(split):
    manifest = json.loads((ROOT / "manifest.json").read_text("utf8"))
    data = (ROOT / f"{split}.jsonl").read_text("utf8")
    sha = hashlib.sha256(data.encode()).hexdigest()
    if sha != manifest["sha256_utf8_lf"][split]:
        raise ValueError("Unexpected language fixture checksum")
    return sha, [
        parse(**json.loads(line), region="mixed", family=f"{split}-{i}")
        for i, line in enumerate(data.splitlines())
    ]


def masker_for(profile):
    languages = PACKS if profile != "all" else (*PACKS, "en", "ar")
    options = {"languages": languages, "regions": ("gcc", "eg", "pk"), "device": -1}
    if profile == "rules":
        return Masker(**options, ner=False)
    if profile == "gliner":
        from benchmarks.external import gliner

        detect = gliner("multi")

        class GlinerRecognizer(Recognizer):
            name = "gliner_multi"

            def analyze(self, data):
                return list(detect(data.text))

        pack = RecognizerPack(recognizers=lambda: [GlinerRecognizer()])
        return Masker(**options, ner=False, custom_packs=[pack])
    if profile in ("shared", "all"):
        return Masker(**options, ner=True, multilingual_ner=True).load()
    # Only these benchmark processes substitute a comparison checkpoint.
    with patch.object(multilingual, "MODEL", CANDIDATES[profile]):
        return Masker(**options, ner=True, multilingual_ner=True).load()


def evaluate(profile, split, show_errors=False):
    digest, records = cases(split)
    start = time.perf_counter()
    masker = masker_for(profile)
    cold = time.perf_counter() - start
    masker.mask("Je m'appelle Sara.")
    rows = []
    times = []
    repeats = 1 if profile in ("deberta", "wikiann", "gliner") else 3
    for repeat in range(repeats):
        for i, case in enumerate(records):
            start = time.perf_counter()
            result = masker.mask(case.text, operator="redact")
            times.append(1000 * (time.perf_counter() - start))
            spans = [(e.type, e.start, e.end) for e in result.entities]
            row = (case, spans, result.text)
            if repeat == 0:
                rows.append(row)
                if show_errors and tuple(spans) != case.gold:
                    print(case.family, case.text, result.text)
            elif rows[i] != row:
                raise ValueError("Different output on repeat")
    summary = score(rows)
    print(profile, split, summary["micro"]["counts"])
    return dict(
        profile=profile,
        split=split,
        repeats=repeats,
        source=fingerprint(),
        dataset=digest,
        python=platform.python_version(),
        versions={p: metadata.version(p) for p in ("torch", "transformers", "tokenizers")}
        if profile != "rules"
        else {},
        cold_seconds=round(cold, 3),
        p50_ms=round(median(times), 3),
        p95_ms=round(sorted(times)[int(0.95 * len(times))], 3),
        peak_mib=round(peak_mib(), 2),
        **summary,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=["rules", *CANDIDATES, "gliner", "all"])
    parser.add_argument("--split", choices=["dev", "holdout", "followup"], default="dev")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--show-dev-errors", action="store_true")
    args = parser.parse_args()
    for key in ("HF_HUB_OFFLINE", "HF_HUB_DISABLE_TELEMETRY"):
        os.environ[key] = "1"
    for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ[key] = "2"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    report = evaluate(args.profile, args.split, args.show_dev_errors and args.split == "dev")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf8")
