"""Run one frozen CPU engine per fresh Python process."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
import time
from contextlib import suppress
from importlib import metadata
from pathlib import Path

from benchmarks.metrics import dataset, score


def peak_mib():
    if os.name == "nt":
        import psutil

        return psutil.Process().memory_info().peak_wset / 2**20
    import resource

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / (2**20 if platform.system() == "Darwin" else 1024)


def engine(name):
    from cloakix import Masker

    if name in ("gliner", "multi", "presidio"):
        from benchmarks.external import external

        return external(name)
    options = {}
    if name.startswith("expanded"):
        options = dict(languages=("ar", "en", "ur"), regions=("gcc", "eg", "pk"))
    masker = Masker(**options, ner=name.endswith("ner"), device=-1).load()

    def predict(text):
        result = masker.mask(text, operator="redact")
        return [(e.type, e.start, e.end) for e in result.entities], result.text

    return predict


def fingerprint():
    import cloakix

    root = Path(cloakix.__file__).parent
    sha = hashlib.sha256()
    for file in sorted(root.rglob("*.py")):
        sha.update(file.relative_to(root).as_posix().encode())
        sha.update(file.read_text("utf8").encode())
    return sha.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "engine",
        choices=["rules", "ner", "expanded", "expanded-ner", "gliner", "multi", "presidio"],
    )
    parser.add_argument("--split", choices=["dev", "holdout"], default="dev")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    for key in ("HF_HUB_OFFLINE", "HF_HUB_DISABLE_TELEMETRY", "TRANSFORMERS_OFFLINE"):
        os.environ[key] = "1"
    for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ[key] = "2"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    digest, cases = dataset(args.split)
    start = time.perf_counter()
    predict = engine(args.engine)
    cold = time.perf_counter() - start
    predict("Hello from Riyadh. مرحبا من جدة")
    times = []
    rows = []
    cpu = time.process_time()
    for repeat in range(3):
        for i, case in enumerate(cases):
            start = time.perf_counter()
            spans, rendered = predict(case.text)
            times.append(time.perf_counter() - start)
            if repeat == 0:
                rows.append((case, spans, rendered))
            elif rows[i][1:] != (spans, rendered):
                raise RuntimeError("Unstable predictions")
    cpu = time.process_time() - cpu
    times.sort()
    chars = sum(len(c.text) for c in cases)
    versions = {}
    for package in ("cloakix", "torch", "transformers", "gliner", "presidio-analyzer", "spacy"):
        with suppress(metadata.PackageNotFoundError):
            versions[package] = metadata.version(package)
    stats = dict(
        cold_s=round(cold, 4),
        cpu_s=round(cpu, 4),
        peak_mib=round(peak_mib(), 2),
        docs_s=round(len(times) / sum(times), 2),
        chars_s=round(3 * chars / sum(times), 2),
        latency_ms={
            f"p{p}": round(times[math.ceil(len(times) * p / 100) - 1] * 1000, 4)
            for p in (50, 95, 99)
        },
    )
    report = dict(
        engine=args.engine,
        split=args.split,
        sha256=digest,
        source=fingerprint(),
        head=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        dirty=bool(subprocess.check_output(["git", "status", "--porcelain"])),
        versions=versions,
        os=platform.platform(),
        processor=platform.processor(),
        python=platform.python_version(),
        threads=2,
        concurrency=1,
        batch=1,
        warmups=1,
        repeats=3,
        errors=0,
        characters=chars,
        performance=stats,
        **score(rows),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf8")
    print(args.output, report["micro"], stats)


if __name__ == "__main__":
    main()
