"""Optional evaluation adapters. Only read pinned, pre-provisioned snapshots."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from cloakix import Masker
from cloakix.merge import resolve
from cloakix.recognizers.base import Detection

SNAPSHOTS = {
    "multi": ("urchade/gliner_multi-v2.1", "443d26d654e0324125a96bebd8e796c14ff2efe6"),
    "tokenizer": ("microsoft/mdeberta-v3-base", "a0484667b22365f84929a935b5e50a51f71f159d"),
    "gliner": ("knowledgator/gliner-pii-base-v1.0", "61726e0ad791dcab3e29339bbec3ad42ded65641"),
    "presidio": ("spacy/en_core_web_sm", "8fb6f8155286360bf5486fe399e2738d1df7ded2"),
}
PII = {
    "name": "PERSON",
    "phone number": "PHONE",
    "email address": "EMAIL",
    "location": "LOCATION",
    "date": "DATE",
    "national id": "NATIONAL_ID",
    "passport number": "PASSPORT",
    "medical record number": "MRN",
    "insurance number": "INSURANCE_NUMBER",
    "reference number": "REFERENCE_NUMBER",
    "iban": "IBAN",
    "address": "ADDRESS",
}
PRESIDIO = {
    "PERSON": "PERSON",
    "LOCATION": "LOCATION",
    "PHONE_NUMBER": "PHONE",
    "DATE_TIME": "DATE",
    "EMAIL_ADDRESS": "EMAIL",
    "IBAN_CODE": "IBAN",
    "CREDIT_CARD": "CREDIT_CARD",
    "IP_ADDRESS": "IP_ADDRESS",
    "URL": "URL",
    "US_PASSPORT": "PASSPORT",
}


def snapshot(name):
    home = Path(os.getenv("HF_HOME", Path.home() / ".cache" / "huggingface"))
    model, rev = SNAPSHOTS[name]
    path = Path(os.getenv("HF_HUB_CACHE", home / "hub")) / ("models--" + model.replace("/", "--"))
    return (path / "snapshots" / rev).resolve(strict=True)


def gliner(name):
    from gliner import GLiNER

    path = snapshot(name)
    if name == "gliner":
        model = GLiNER.from_pretrained(str(path), local_files_only=True)
        labels = PII
    else:
        # Point at the exact tokenizer revision without modifying the user's cache.
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            config = json.loads((path / "gliner_config.json").read_text("utf8"))
            config["model_name"] = str(snapshot("tokenizer"))
            (dest / "gliner_config.json").write_text(json.dumps(config), encoding="utf8")
            shutil.copyfile(path / "model.safetensors", dest / "model.safetensors")
            model = GLiNER.from_pretrained(str(dest), local_files_only=True)
        labels = {"person": "PERSON", "location": "LOCATION"}

    def detect(text):
        for p in model.predict_entities(text, list(labels), threshold=0.5):
            yield Detection(labels[p["label"]], p["start"], p["end"], p["score"], name)

    return detect


def presidio():
    from unittest.mock import patch

    import tldextract
    from presidio_analyzer import AnalyzerEngine
    from presidio_analyzer.nlp_engine import SpacyNlpEngine

    nlp = SpacyNlpEngine(models=[{"lang_code": "en", "model_name": str(snapshot("presidio"))}])
    analyzer = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])
    offline = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)

    def detect(text):
        with patch.object(tldextract, "extract", offline):
            results = analyzer.analyze(
                text=text, language="en", entities=list(PRESIDIO), score_threshold=0.5
            )
        for p in results:
            yield Detection(PRESIDIO[p.entity_type], p.start, p.end, p.score, "presidio")

    return detect


def external(name):
    detect = presidio() if name == "presidio" else gliner(name)
    rules = (
        Masker(ner=False, languages=("ar", "en", "ur"), regions=("gcc", "eg", "pk"))
        if name == "multi"
        else None
    )

    def predict(text):
        found = list(detect(text))
        if rules:
            found.extend(
                Detection(e.type, e.start, e.end, e.score, e.recognizer)
                for e in rules.analyze(text)
            )
        spans = [(e.type, e.start, e.end) for e in resolve(found, text)]
        rendered = text
        for _, a, b in reversed(spans):
            rendered = rendered[:a] + "[REDACTED]" + rendered[b:]
        return spans, rendered

    return predict
