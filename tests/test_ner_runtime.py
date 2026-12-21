"""Exercise model lifetime and batch geometry without ML dependencies."""

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from types import SimpleNamespace

import pytest

from cloakix import Masker
from cloakix.ner import transformers_ner
from cloakix.ner.spec import NerModelSpec
from cloakix.ner.transformers_ner import TransformersNerRecognizer, _chunks


def spec(revision="v1"):
    return NerModelSpec("en", "test-only/fake", revision, {"PER": "PERSON"})


def test_concurrent_model_startup(monkeypatch):
    calls = []

    def create(model):
        time.sleep(0.01)
        calls.append(model.spec.revision)
        return object()

    monkeypatch.setattr(TransformersNerRecognizer, "_create_pipeline", create)
    models = [TransformersNerRecognizer(spec(), device=device) for device in ["cpu", -1, None] * 4]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda m: m.load(), models * 2))
    assert calls == ["v1"]
    assert len({id(m._lock) for m in models}) == 1
    assert len({id(m._pipe) for m in models}) == 1
    other = TransformersNerRecognizer(spec("v2"))
    other.load()
    assert other._pipe is not models[0]._pipe
    assert calls == ["v1", "v2"]


def test_unsupported_python_rejects_model_load_before_import(monkeypatch):
    monkeypatch.setattr(transformers_ner, "sys", SimpleNamespace(version_info=(3, 10)))
    with pytest.raises(ImportError, match=r"Python 3\.11"):
        TransformersNerRecognizer(spec("unsupported")).load()


def test_offline_failure_can_retry_and_restores_settings(monkeypatch):
    import os

    seen = []
    settings = {"verbosity": 1, "progress": True}
    log = SimpleNamespace(
        get_verbosity=lambda: settings["verbosity"],
        is_progress_bar_enabled=lambda: settings["progress"],
        set_verbosity_error=lambda: settings.update(verbosity=9),
        set_verbosity=lambda v: settings.update(verbosity=v),
        disable_progress_bar=lambda: settings.update(progress=False),
        enable_progress_bar=lambda: settings.update(progress=True),
    )

    def factory(task, **kwargs):
        seen.append(kwargs)
        if len(seen) == 1:
            raise OSError("missing offline artifact")
        return SimpleNamespace(
            tokenizer=SimpleNamespace(model_max_length=10**25),
            model=SimpleNamespace(config=SimpleNamespace(max_position_embeddings=512)),
        )

    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    # Simulate a supported model runtime even when the core suite runs on 3.10.
    monkeypatch.setattr(transformers_ner, "sys", SimpleNamespace(version_info=(3, 11)))
    monkeypatch.setenv("DISABLE_SAFETENSORS_CONVERSION", "prior")
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(pipeline=factory))
    monkeypatch.setitem(sys.modules, "transformers.utils", SimpleNamespace(logging=log))
    model = TransformersNerRecognizer(spec("unavailable"))
    with pytest.raises(OSError, match="missing offline"):
        model.load()
    assert os.environ["DISABLE_SAFETENSORS_CONVERSION"] == "prior"
    assert settings == {"verbosity": 1, "progress": True}
    model.load()
    assert model._pipe.tokenizer.model_max_length == 512
    assert seen[1]["stride"] == 32 and seen[1]["use_fast"]
    assert seen[1]["revision"] == "unavailable"


def test_bounded_pipeline_batches_and_order():
    sizes = []

    def pipe(chunks, **kwargs):
        def find(text):
            return [{"entity_group": "PER", "start": 0, "end": 2, "score": 0.99}]

        if isinstance(chunks, str):
            sizes.append(1)
            return find(chunks)
        assert kwargs["num_workers"] == 0
        sizes.append(len(chunks))
        return [find(t) for t in chunks]

    model = TransformersNerRecognizer(spec())
    model._pipe = pipe
    m = Masker(ner=False, languages=["en"], regions=[])
    m._ner = [model]
    texts = ["Sara", "John", "", "Max", "Ada", "Tom", "Eva", "Sam", "Amyعمر"]
    results = m.mask_batch(iter(texts))
    assert sizes == [3, 4, 1]
    assert [r.text for r in results] == ["<PERSON_1>"] * 2 + [""] + ["<PERSON_1>"] * 5 + [
        "<PERSON_1>عمر"
    ]


def test_overlapping_outer_chunks():
    text = "one two three four five six seven eight nine ten " * 20
    parts = list(_chunks(text, 64))
    assert all(text[i : i + len(s)] == s and len(s) <= 64 for i, s in parts)
    assert all(i < j < i + len(s) for (i, s), (j, _) in pairwise(parts))
    assert parts[-1][0] + len(parts[-1][1]) == len(text)
    with pytest.raises(ValueError, match="positive"):
        TransformersNerRecognizer(spec(), max_chars=0)
