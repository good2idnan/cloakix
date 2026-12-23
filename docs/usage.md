# Usage

## Install

Use Python 3.11+ for this installation. The rules engine also runs on 3.10,
where the `ner`, `frameworks` and `pdf` extras skip their dependencies.
Use `Masker(ner=True)` or `CLOAKIX_NER=true` on the API to require model
loading. The default auto mode falls back to rules when Transformers is missing.

```bash
git clone https://github.com/good2idnan/cloakix.git
cd cloakix
pip install -e ".[ner,api]"
```

| Extra | Adds |
|---|---|
| *(none)* | Rules, validators and operators. No third-party dependencies |
| `ner` | PyTorch and Transformers for Arabic and English (~870 MB total) and an opt-in shared model (~539 MB) |
| `api` | REST API and local playground (FastAPI, Uvicorn) |
| `office` | Excel and Word files (openpyxl, python-docx, defusedxml) |
| `pdf` | Text-only PDF copies (pypdf, PDFium, ReportLab, Pillow, fpdf2, HarfBuzz) |

## Mask text

```python
from cloakix import Masker

masker = Masker()  # Arabic + English, GCC + Egypt, healthcare
result = masker.mask("اسمي أحمد العتيبي، جوالي ٠٥٥١٢٣٤٥٦٧، رقم الملف 778812")

result.text       # 'اسمي <PERSON_1>، جوالي <PHONE_1>، رقم الملف <MRN_1>'
result.entities   # [Entity(type='PERSON', start=5, end=17, score=0.99, recognizer='ner_ar'), ...]
```

- `masker.analyze(text)` returns the entities without changing the text.
- `masker.mask_batch(texts)` masks a list of texts.
- Entities hold only the type, position and score, never the original value, so they are safe
  to log.

## Mask values you already know

When a text is linked to a record, pass the values you know. They are masked wherever they
appear, in any format:

```python
masker.mask(
    "سلمان يقول التعامل ممتاز، اتصلوا عليه 055 999 8877",
    known={"PERSON": ["سلمان الدوسري"], "PHONE": ["0559998877"]},
).text
# '<PERSON_1> يقول التعامل ممتاز، اتصلوا عليه <PHONE_1>'
```

## Operators

```python
Masker(operator="tag")                       # <PHONE_1>   (default; same value -> same number)
Masker(operator="type")                      # <PHONE>
Masker(operator="redact")                    # [REDACTED]
Masker(operator="mask")                      # ******4567
Masker(operator="hash", hash_key="secret")   # <PHONE_a005edc353e6>  stable across calls
Masker(operators={"EMAIL": "mask"})          # per-type override
masker.mask(text, operator="redact")         # per-call override
```

Use `hash` when the same person must get the same token in different rows, for example
comments stored in a database. Keep the key secret (`CLOAKIX_HASH_KEY`): anyone who has it can
link tokens to values they already know.

## Options

| Option | Default | Meaning |
|---|---|---|
| `languages` | `("ar", "en")` | Arabic, English and experimental `ur`, `ur-Latn`, `hi`, `fr`, `de`, `es` |
| `regions` | `("gcc", "eg")` | `gcc`, `sa`, `ae`, `qa`, `kw`, `bh`, `om`, `eg` and experimental `pk` |
| `custom_packs` | `()` | [Application-specific recognizers and types](custom-packs.md) |
| `domains` | `("healthcare",)` | Industry packs |
| `ner` | `None` | `None` uses installed Arabic and English NER support. `False` selects rules only. `True` requires NER for packs that declare a model. |
| `multilingual_ner` | `False` | Enable [one shared model](multilingual.md) for the six experimental languages. Requires the NER extra and at least one compatible language. |
| `entities` | all but `ORGANIZATION` | Types to mask |
| `keep` | `()` | Types to leave unmasked, e.g. `["LOCATION", "DATE"]` or `["PUBLIC_FIGURE"]` |
| `operator` / `operators` | `"tag"` / `{}` | Replacement style (see above) |
| `score_threshold` | `0.5` | Minimum confidence to mask |
| `catch_all_numbers` | `True` | Mask any other number with 6+ digits as `ID_NUMBER` |
| `device` | CPU | Torch device for the models (`0` or `"cuda"` for GPU) |

Arabic name rules give a score that shows how sure they are: `0.85` for a known given name
(`الدكتورة سلمى`), `0.8` after `اسمي`, `0.7` for a name that is also a word (`منير`) or a
longer unknown name, and `0.55` for one unknown word after a title (`الدكتور صخر`). Words that
look like verbs, adverbs, numbers or nouns are not taken at all. Raise `score_threshold` to `0.6`
to drop the weakest guesses; this masks fewer rare names.

## Command line

Use `language_hint` on `mask`, `mask_batch` or `analyze` for ambiguous language runs.
The [routing guide](urdu-pakistan.md) describes the limits of this heuristic.

```bash
cloakix mask "Dr. Sara called from +971 50 123 4567"
cloakix mask --json < comment.txt
cloakix mask --no-ner --operator redact "..."
cloakix mask --no-ner --languages en,ur --regions pk --language-hint ur "میرا نام علی ہے۔"
cloakix entities
cloakix download-models
cloakix serve --port 8000
```

## Models and offline use

| Language | Model | License | Size |
|---|---|---|---|
| Arabic | [CAMeL-Lab/bert-base-arabic-camelbert-mix-ner](https://huggingface.co/CAMeL-Lab/bert-base-arabic-camelbert-mix-ner) | Apache-2.0 | ~436 MB |
| English | [dslim/bert-base-NER](https://huggingface.co/dslim/bert-base-NER) | MIT | ~433 MB |
| Experimental packs | [Davlan multilingual DistilBERT](https://huggingface.co/Davlan/distilbert-base-multilingual-cased-ner-hrl) | AFL-3.0 per model card | ~539 MB |

- Models are pinned to an exact commit, downloaded on first use and cached in
  `~/.cache/huggingface`.
- For servers without internet, run `cloakix download-models` once (or use the Docker image),
  then set `HF_HUB_OFFLINE=1` **before starting Python**. Call
  `Masker(ner=True).load()` before accepting requests. Missing required artifacts
  raise a startup error. Use `ner=False` for a rules-only deployment.
- Without models, names are found only after titles and introductions (`الدكتور`, `Dr.`,
  `اسمي` …), after relatives and staff before a given name (`ابني فهد`) and in sign-offs.
