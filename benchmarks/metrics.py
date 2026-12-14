"""Exact original offsets and coverage of the actual redacted text."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from cloakix.entities import ENTITIES
from cloakix.operators import Replacer

ROOT = Path(__file__).parent / "datasets" / "v1"
TAG = re.compile(r"\[([A-Z_]+):([^\[\]]+)\]")
Span = tuple[str, int, int]


@dataclass(frozen=True)
class Case:
    language: str
    region: str
    family: str
    text: str
    gold: tuple[Span, ...]


def parse(sample: str, **metadata: str) -> Case:
    text = ""
    spans = []
    last = 0
    for match in TAG.finditer(sample):
        kind, value = match.groups()
        if kind not in ENTITIES or not value.strip():
            raise ValueError("Invalid annotation")
        text += sample[last : match.start()]
        spans.append((kind, len(text), len(text) + len(value)))
        text += value
        last = match.end()
    text += sample[last:]
    if "[" in text or "]" in text:
        raise ValueError("Malformed annotation")
    return Case(**metadata, text=text, gold=tuple(spans))


def dataset(split: str) -> tuple[str, list[Case]]:
    digest = json.loads((ROOT / "manifest.json").read_text("utf8"))["sha256_utf8_lf"][split]
    raw = (ROOT / f"{split}.jsonl").read_text("utf8")
    if hashlib.sha256(raw.encode()).hexdigest() != digest:
        raise ValueError("Dataset changed. Version and freeze a new split first.")
    return digest, [parse(**json.loads(line)) for line in raw.splitlines()]


def ratio(a, b):
    return round(a / b, 5) if b else None


def wilson(x, n):
    if not n:
        return None
    z = 1.96
    mid = x + z * z / 2
    delta = z * (x * (1 - x / n) + z * z / 4) ** 0.5
    return [round((mid + sign * delta) / (n + z * z), 5) for sign in (-1, 1)]


def exact(counts):
    tp, fp, fn = (counts[key] for key in ("tp", "fp", "fn"))
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        f1=ratio(2 * tp, 2 * tp + fp + fn),
        fnr=ratio(fn, tp + fn),
    )


def summarize(c):
    return dict(
        **exact(c),
        counts=dict(c),
        clean_fp_rate=ratio(c["changed"], c["clean"]),
        extra_char_rate=ratio(c["extra_chars"], c["public_chars"]),
        mention_leak=ratio(c["leaks"], c["mentions"]),
        document_leak=ratio(c["leaky"], c["sensitive"]),
        document_ci95=wilson(c["leaky"], c["sensitive"]),
    )


def partial_policy(rows):
    """Count gold mentions with any letter or digit still visible under operator=mask."""
    mentions = leaks = sensitive = leaky = 0
    for case, predictions, _ in rows:
        replace = Replacer("mask")
        hidden = set()
        for kind, a, b in predictions:
            value = case.text[a:b]
            output = replace(kind, value)
            if kind == "EMAIL" and "@" in value:
                hidden.update(range(a + 1, a + value.index("@")))
            else:
                if len(value) != len(output):
                    raise ValueError("Unknown partial replacement geometry")
                hidden.update(a + i for i, ch in enumerate(output) if ch == "*")
        visible = sum(
            any(case.text[i].isalnum() and i not in hidden for i in range(a, b))
            for _, a, b in case.gold
        )
        mentions += len(case.gold)
        leaks += visible
        sensitive += int(bool(case.gold))
        leaky += int(bool(visible))
    return dict(
        leaks=leaks,
        leaky=leaky,
        mention_leak=ratio(leaks, mentions),
        document_leak=ratio(leaky, sensitive),
        document_ci95=wilson(leaky, sensitive),
    )


def score(rows):
    groups = defaultdict(Counter)
    types = defaultdict(Counter)
    for case, predictions, rendered in rows:
        # Require a one-to-one correspondence between masked offsets and rendered output.
        parts = []
        last = 0
        covered = set()
        for _, a, b in predictions:
            if not last <= a < b <= len(case.text):
                raise ValueError("Invalid prediction offsets")
            parts.extend([case.text[last:a], "[REDACTED]"])
            covered.update(range(a, b))
            last = b
        if "".join([*parts, case.text[last:]]) != rendered:
            raise ValueError("Output disagrees with predicted redactions")
        gold, pred = set(case.gold), set(predictions)
        protected = {i for _, a, b in gold for i in range(a, b)}
        leaks = sum(not covered.issuperset(range(a, b)) for _, a, b in gold)
        counts = Counter(
            documents=1,
            sensitive=int(bool(gold)),
            clean=int(not gold),
            changed=int(not gold and bool(pred)),
            leaky=int(bool(leaks)),
            leaks=leaks,
            mentions=len(gold),
            extra_chars=len(covered - protected),
            public_chars=len(case.text) - len(protected),
        )
        for key, spans in (("tp", pred & gold), ("fp", pred - gold), ("fn", gold - pred)):
            counts[key] = len(spans)
            for kind, _, _ in spans:
                types[kind][key] += 1
        groups["all"].update(counts)
        groups[case.language].update(counts)
    total = groups.pop("all")
    languages = {key: summarize(c) for key, c in groups.items()}
    macro = {}
    for metric in ("precision", "recall", "f1", "fnr"):
        values = [v[metric] for v in languages.values() if v[metric] is not None]
        macro[metric] = round(mean(values), 5) if values else None
    return dict(
        micro=summarize(total),
        partial_policy=partial_policy(rows),
        language_macro=macro,
        languages=languages,
        entities={key: exact(c) for key, c in types.items()},
        person=exact(types["PERSON"]),
    )
