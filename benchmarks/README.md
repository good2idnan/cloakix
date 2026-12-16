# Cloakix multilingual CPU pilot

The [six-language model comparison](LANGUAGES.md) uses separate synthetic data.
The [follow-up comparison](SOUTH_ASIAN.md) tracks changes to name detection
in Urdu, Hindi and Roman Urdu, including a separate 36-document test.
The [Arabic name check](NAMES_AR.md) measures the Arabic title rules on colloquial
hospital feedback, per recognizer.
The original Phase 1 report below describes the earlier source fingerprint.

See the [held-out comparison](REPORT.md) for measured results and deployment guidance.
The two [v1 splits](datasets/v1/manifest.json) each contain 42 original synthetic records.
No customer records were used. Labels are provisional pending independent fluent review.
This small sample tests implementation behavior. It cannot demonstrate production recall.

## Reproduce the measurements

Run from the repository root with the project installed or its `src` on `PYTHONPATH`.
On Windows install `psutil==7.2.2` for peak working set measurements.
The reports used CPython 3.12.11, Windows, an Intel Core Ultra 7 155H and two
CPU threads. The library's rules remain dependency-free.

```sh
python -m pytest -q benchmarks
python -m benchmarks.run expanded --split dev --output local-dev.json
python -m benchmarks.run expanded --split holdout --output local-holdout.json
```

Each invocation reads one checksum-locked split and creates one aggregate JSON file.
Use a new process per profile. Keep the supplied reports intact. For replication,
write the same filenames under another directory, then run
`python -m benchmarks.reproduce PATH_TO_SECOND_DIRECTORY` to compare all held-out
counts, rates, source fingerprints, datasets and package versions. Results include
CPU time, cold initialization, peak memory and nearest-rank warm latency. The clock
starts at engine construction, after importing the core and reading fixtures.
GLiNER Multi initialization includes staging a private temporary copy of its weights
to point at the exact tokenizer revision. No model weights are added to this repo.

| Report suffix | Configuration |
|---|---|
| rules, ner | Pre-Phase 1 source, with rules alone or both original NER models |
| default, default-ner | Updated source with original language and region selections |
| expanded, expanded-ner | Updated source with Arabic, English, Urdu, GCC, Egypt and Pakistan, with or without the two original models |
| multi | Same expanded rules plus GLiNER Multi v2.1 with person and location labels |
| gliner | Standalone GLiNER PII with twelve fixed prompts |
| presidio | Standalone Presidio Analyzer with the English spaCy pipeline |

For the reference use a separate source copy of commit
`2b04e074c844d2212dd39aea58675ec15b2a5687` with [reference.patch](reference.patch)
applied to include pre-existing local fixes. Put that copy's `src` first on
`PYTHONPATH` and use this repository's benchmark scripts. The updated default
profiles use the same `rules` and `ner` command arguments with the updated package.
Recorded `source` hashes include package Python paths and contents with LF line endings.
Both revisions are local builds of 0.1.7. The version number alone cannot identify them.

With the two model environments provisioned, use the matrix helper to launch all
nine processes in sequence. Replace the two local paths below with the prepared
reference source directory and the Multi environment's Python executable.

```sh
python -m benchmarks.matrix --split holdout --reference-src ../reference/src --multi-python ../multi/bin/python --output .venv/repeat
python -m benchmarks.reproduce .venv/repeat
```

## Models, rights and exclusions

Provision only the listed [snapshot files and revisions](artifacts.json) in the
Hugging Face cache. Check them with `python -m benchmarks.assets`. Cache verification
reads the actual files and makes no requests. Set `HF_HUB_OFFLINE=1` before startup.
The runner also sets offline mode and uses the bundled suffix list with Presidio.
No additional models or datasets are cleared for redistribution by this experiment.

* The original [Arabic](https://huggingface.co/CAMeL-Lab/bert-base-arabic-camelbert-mix-ner)
  and [English](https://huggingface.co/dslim/bert-base-NER) models use their packaged
  tokenizers, PyTorch 2.14.1 and Transformers 5.19.0. PERS or PER maps to PERSON,
  LOC to LOCATION and ORG to ORGANIZATION, which is kept by default. Existing
  Apache-2.0 and MIT notices remain in [NOTICE](../NOTICE).
* [GLiNER Multi v2.1](https://huggingface.co/urchade/gliner_multi-v2.1)
  declares Apache-2.0. The [mDeBERTa tokenizer](https://huggingface.co/microsoft/mdeberta-v3-base)
  uses SentencePiece. Multi needed its own environment with Transformers 4.57.3,
  huggingface-hub 0.36.0, tokenizers 0.22.2, sentencepiece 0.2.3 and protobuf 7.36.1.
  [GLiNER PII](https://huggingface.co/knowledgator/gliner-pii-base-v1.0)
  uses its bundled tokenizer and declares Apache-2.0. Both ran with GLiNER 0.2.30
  and threshold 0.50. Both are evaluation-only pending data rights review.
* Presidio Analyzer 2.2.366 used [en_core_web_sm](https://huggingface.co/spacy/en_core_web_sm)
  3.7.1 (MIT) on spaCy 3.8.21. spaCy warned of a version mismatch. Treat these
  results as exploratory. Only English is configured. Other slices measure
  out-of-scope behavior. See the [exact prompt and label mappings](external.py).
* IndicNER access returned HTTP 401. No credentials or terms were supplied for
  [IndicNER](https://huggingface.co/ai4bharat/IndicNER) or the separate gated
  [REDACT evaluation](https://huggingface.co/datasets/guneeshv/REDACT-PII-Benchmark).
  Urdu CLASSER awaits training-subset and rights evidence. XLM-R and MiniLM need
  trained heads. See [candidate review](../DEVELOPMENT_ROADMAP.md#4-model-selection-and-evaluation).
  None of these were scored. No training or GPU trial was performed.

## Measurement definitions

* Cases use `[TYPE:value]` annotations in the original script. The parser reconstructs
  original half-open code-point offsets. Tests verify every slice and check disjoint
  template identifiers and complete labeled values. The short examples share common
  language and vocabulary. There is no randomized generation or training.
* An exact true positive has the same type, start and end as one gold mention.
  Micro scores pool counts. Language macro scores average defined rates over slices.
  FNR is missed mentions divided by gold mentions. Empty denominators are null.
  PERSON is the common label. All other enabled types count in full-task scores.
  The external comparison uses each detector's own outputs with the same overlap
  resolver and redaction renderer. Presidio uses only the listed mapped labels.
* The runner verifies the full rendered output against every reported redaction.
  A wrong type still protects the covered characters. Any uncovered part of a
  required span counts as a leak. Document rates count each sensitive document
  once and include a 95% Wilson interval. Partial policy separately replays the
  Cloakix mask operator and counts mentions with any visible letter or digit.
  Intentional partial display is unsuitable for a full-redaction policy.
* Over-masking tracks changed clean records and the fraction of characters
  outside the gold spans that were removed. Each process uses one warm-up,
  one document per request and three timed passes. Predictions must be identical
  between passes. Repetitions do not increase the number of independent examples.
  Each frozen comparison uses the same v1 data. A fresh holdout is required for
  confirming changes inspired by these results.
