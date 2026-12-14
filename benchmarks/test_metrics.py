import json

import pytest

from benchmarks.languages import PACKS, cases
from benchmarks.metrics import ROOT, TAG, Case, dataset, score


def test_language_splits():
    values = set()
    for split in ("dev", "holdout", "followup"):
        _, records = cases(split)
        languages = ("ur", "ur-Latn", "hi") if split == "followup" else PACKS
        assert {c.language for c in records} == set(languages)
        for lang in languages:
            group = [c for c in records if c.language == lang]
            assert len(group) == 12
            assert sum(not c.gold for c in group) == (4 if split == "followup" else 3)
        mentions = {c.text[a:b].casefold() for c in records for _, a, b in c.gold}
        assert not (mentions & values)
        values.update(mentions)
        assert all(c.text[a:b].strip() for c in records for _, a, b in c.gold)


def test_frozen_annotations():
    seen = set()
    for split in ("dev", "holdout"):
        _, cases = dataset(split)
        lines = (ROOT / f"{split}.jsonl").read_text("utf8").splitlines()
        values = set()
        for row, case in zip(lines, cases, strict=True):
            sample = json.loads(row)["sample"]
            assert case.text == TAG.sub(r"\2", sample)
            assert [(t, case.text[a:b]) for t, a, b in case.gold] == TAG.findall(sample)
            values.update(case.text[a:b].casefold() for _, a, b in case.gold)
            values.update([case.family, case.text.casefold()])
        assert not values & seen
        seen.update(values)


def test_leakage_counts_partial_and_repeated_values():
    case = Case("en", "pk", "repeat", "Ann Ann", (("PERSON", 0, 3), ("PERSON", 4, 7)))
    pred = [("PERSON", 0, 2), ("LOCATION", 4, 7)]
    summary = score([(case, pred, "[REDACTED]n [REDACTED]")])["micro"]
    assert summary["mention_leak"] == 0.5 and summary["document_leak"] == 1
    assert summary["fn"] == 2 and summary["clean_fp_rate"] is None
    with pytest.raises(ValueError, match="Output"):
        score([(case, pred, case.text)])


def test_partial_operator_visible_suffix():
    gold = (("PHONE", 0, 10),)
    report = score([(Case("en", "sa", "call", "0551234567", gold), gold, "[REDACTED]")])
    assert report["partial_policy"]["mention_leak"] == 1
    assert report["micro"]["mention_leak"] == 0
