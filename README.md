<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/cloakix-dark.png">
    <img src="docs/assets/cloakix-light.png" width="246" alt="Cloakix">
  </picture>
</h1>

**Mask personal data locally before sending text to an LLM, database or log.**

[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB.svg?logo=python&logoColor=white)](pyproject.toml)
[![Docker](https://img.shields.io/badge/docker-ready-2496ED.svg?logo=docker&logoColor=white)](docs/api.md)
[![Languages](https://img.shields.io/badge/languages-2%20default%20%2B%206%20experimental-413983.svg)](docs/multilingual.md)

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/demo-still.png">
  <img src="docs/assets/demo.gif" alt="Cloakix masks names, phone numbers, IDs, medical record numbers and emails in Arabic, English and six more languages, redacts CSV columns with the cloakix file command, masks LLM prompts and restores the reply once, and runs as a REST API in Docker." width="896">
</picture>

[Full HD demo (MP4, 24 seconds)](https://raw.githubusercontent.com/good2idnan/cloakix/main/docs/assets/demo.mp4)

[Quick start](#quick-start) · [What it detects](#what-it-detects) · [Under the hood](#under-the-hood) · [REST API](docs/api.md) · [Docs](docs/usage.md) · [Four-phase plan](DEVELOPMENT_ROADMAP.md#four-phase-plan)

</div>

---

Cloakix finds personal identifiers (names, phone numbers, national IDs, payment cards, IBANs,
medical record numbers and more) and replaces them with safe tags such as `<PERSON_1>`.
It is built for **Arabic, English and mixed text**, with validated formats for the **Gulf (GCC)
and Egypt**.

The [multilingual pilot](docs/multilingual.md) adds Urdu, Roman Urdu, Hindi, French,
German and Spanish rules. One optional model serves all six. The independent
[Pakistan pack](docs/urdu-pakistan.md) covers identity numbers, phones and cities.
Use [custom packs](docs/custom-packs.md) to add application-specific recognizers.

## Why Cloakix

- **Arabic-first.** Handles Arabic-Indic digits (`٠٥٥…`), hidden Unicode characters, diacritics,
  attached prefixes (`للدكتور`, `ورقم`) and Arabic/English mixed in one sentence.
- **Validated regional formats.** National IDs, phones and IBANs are checked with check digits
  or structure rules, not just matched with a pattern.
- **Context-aware.** Numbers with no fixed format, such as file, order or account numbers, are
  found from nearby words like `MRN`, `رقم الملف`, `order` or `حساب`.
- **Local processing.** Rules run offline. Optional models may download on first use.
  Review outputs for missed values before sharing them. The partial masking operator keeps
  some characters visible.
- **Use it from any stack.** A Python library, a CLI for text and files, a REST API, a Docker
  image and an experimental LLM privacy gateway.
- **Review documents locally.** Mask one file or a folder. Optional readers create
  simplified copies of Excel, Word and PDF documents.

## Quick start

Use **Python 3.11 or newer** for the models, framework adapters or PDF reader.
Python 3.10 can still run the core rules. On that interpreter, installing
these extras skips their dependencies. Use `Masker(ner=True)` when models
are required so a missing model runtime stops processing.

```bash
git clone https://github.com/good2idnan/cloakix.git && cd cloakix
pip install -e ".[ner,api]"
```

**Python**

```python
from cloakix import Masker

masker = Masker()
masker.mask("New employee Sara Al-Qahtani (Iqama 2012345670) joined on 5 March 2026, mobile 0559998877").text
# 'New employee <PERSON_1> (Iqama <NATIONAL_ID_1>) joined on <DATE_1>, mobile <PHONE_1>'

# Opt in to experimental languages and the Pakistan pack
masker = Masker(languages=["ar", "en", "ur", "hi", "fr"], regions=["gcc", "eg", "pk"])
masker.mask("میرا نام علی خان ہے۔ موبائل 0300 1234567").text
# 'میرا نام <PERSON_1> ہے۔ موبائل <PHONE_1>'
```

**Try the local playground**

From a checkout on Python 3.11+, install the extras and cache the three
pinned models once. The playground runs on your machine.

```shell
python -m pip install -e ".[api,office,pdf,ner]"
cloakix download-models --languages ar,en,ur,hi,fr,de,es --multilingual-ner
cloakix playground
```

Open [127.0.0.1:8077](http://127.0.0.1:8077). **AI + Rules** combines local
named entity recognition with rules for identifiers such as phones, emails,
medical records and national IDs. The browser defaults to this mode when all
three models are cached. For **Rules Only**, omit `ner` and skip the download.
If an AI model fails to load, the playground stops and lets you choose a mode.

In **Text**, try Arabic, English, Urdu, Roman Urdu, Hindi, French, German or
Spanish. Use **Auto** for mixed text or select a language. Choose redaction,
numbered tags or identifier types, then press **Mask text**. Both tabs show
counts by category. All [20 categories](src/cloakix/entities.py) start selected.
Unchecked categories can remain visible in the output.

![Text playground masking English and Arabic names, a location, a date, an email and a phone number](docs/assets/playground-text.png)

In **Documents**, drop files or choose **Try a sample batch**, then **Mask files**.
Select each row to review the original and masked text. Download a single copy
or a ZIP of successful files. Review the complete outputs before sharing.
See the [walkthrough](docs/phase-4-validation.md#local-playground) and
[OCR setup and format limits](docs/documents.md#playground).

![Document playground showing two completed files, category counts, previews and downloads](docs/assets/playground-documents.png)

**Local files and folders**

```bash
cloakix file notes.txt masked.txt
cloakix file visits.csv masked.csv --redact account --scan notes
cloakix batch incoming protected --workers 2
```

The CSV command removes the full account value, scans notes and leaves other
columns unchanged. Batch jobs keep original filenames. Choose a private output
folder outside the input directory.

On Python 3.11+, run `pip install -e ".[office,pdf]"` to add XLSX, DOCX and
simple Latin-text PDF support. For example, run `cloakix file notes.docx copy.docx`.
Use `--preserve-formatting` to keep supported formatting. The playground enables
this by default. Excel formulas are redacted. For scanned PDFs, install
[Tesseract and language packs](docs/documents.md#pdf-and-opt-in-ocr), then
choose the language or pass e.g. `--ocr-language ara`. Review each output
before sharing. OCR can miss identifiers.

**REST API (Docker)**

```bash
docker build -t cloakix . && docker run -d -p 127.0.0.1:8000:8000 cloakix
curl -X POST localhost:8000/v1/mask -H "Content-Type: application/json" \
     -d '{"text": "Call me on +971 50 123 4567"}'
# {"masked_text": "Call me on <PHONE_1>", "entities": [...]}
```

## Examples

<table>
<tr><th>Domain</th><th>Input</th><th>Output</th></tr>
<tr>
<td>Support</td>
<td>Hi, I'm Daniel Brooks. My order #A-559821 never arrived, email daniel.b@gmail.com</td>
<td>Hi, I'm <code>&lt;PERSON_1&gt;</code>. My order #<code>&lt;REFERENCE_NUMBER_1&gt;</code> never arrived, email <code>&lt;EMAIL_1&gt;</code></td>
</tr>
<tr>
<td>Banking</td>
<td dir="rtl">أرجو تحويل المبلغ إلى الآيبان SA03 8000 0000 6080 1016 7519 باسم فيصل العنزي</td>
<td dir="rtl">أرجو تحويل المبلغ إلى الآيبان <code dir="ltr">&lt;IBAN_1&gt;</code> باسم <code dir="ltr">&lt;PERSON_1&gt;</code></td>
</tr>
<tr>
<td>Government</td>
<td dir="rtl">الرقم القومي 29001010112345 وموبايلي 01012345678</td>
<td dir="rtl">الرقم القومي <code dir="ltr">&lt;NATIONAL_ID_1&gt;</code> وموبايلي <code dir="ltr">&lt;PHONE_1&gt;</code></td>
</tr>
<tr>
<td>Healthcare</td>
<td dir="rtl">الدكتور خالد الحربي كان ممتاز، جوالي ٠٥٥١٢٣٤٥٦٧ ورقم الملف 778812</td>
<td dir="rtl">الدكتور <code dir="ltr">&lt;PERSON_1&gt;</code> كان ممتاز، جوالي <code dir="ltr">&lt;PHONE_1&gt;</code> ورقم الملف <code dir="ltr">&lt;MRN_1&gt;</code></td>
</tr>
</table>

Replace with tags (`<PERSON_1>`), types (`<PERSON>`), `[REDACTED]`, partial masks (`******4567`)
or stable keyed hashes. See the [usage guide](docs/usage.md).

## What it detects

| Category | Identifiers |
|---|---|
| **People** | Names in Arabic and English, with or without titles · royal and public figures as their own type · Urdu, Roman Urdu, Hindi, French, German and Spanish (opt-in) |
| **Contact** | Phone numbers (GCC, Egypt, Pakistan opt-in, international), email, URL, social handles, IP addresses |
| **Government IDs** | Saudi ID and Iqama · Emirates ID · Qatar QID · Kuwait Civil ID · Bahrain CPR · Oman Civil No. · Egyptian National ID · Pakistan CNIC and NICOP (opt-in) · passports |
| **Financial** | Payment cards (Luhn) · IBAN (mod-97) · bank accounts · reference/order numbers |
| **Healthcare** | Medical record numbers · insurance numbers |
| **Other** | Dates (Gregorian and Hijri) · addresses and P.O. boxes · cities · any other long number |

Full list with validation rules: [docs/entities.md](docs/entities.md).

## Under the hood

Cloakix combines **rules** and **AI models**:

- **Rules** find everything with a format: phones, national IDs, cards, IBANs, emails, dates,
  cities, and numbers labelled by nearby words such as `رقم الملف`. IDs are verified with
  check digits.
- **AI models** find names and places, which no pattern can describe.

| Part | Technology | Install |
|---|---|---|
| Rules engine | Cloakix's own code (Python standard library only) | included |
| Arabic names and places | [CAMeLBERT-Mix NER](https://huggingface.co/CAMeL-Lab/bert-base-arabic-camelbert-mix-ner), CAMeL Lab, NYU Abu Dhabi (Apache-2.0) | `[ner]`, Python 3.11+ |
| English names and places | [BERT-base NER](https://huggingface.co/dslim/bert-base-NER) (MIT) | `[ner]` |
| Names in the six opt-in languages | [DistilBERT multilingual NER](https://huggingface.co/Davlan/distilbert-base-multilingual-cased-ner-hrl) (AFL-3.0), optional | `[ner]` |
| Model runtime | Hugging Face Transformers + PyTorch, CPU in Docker | `[ner]`, Python 3.11+ |
| REST API and local playground | FastAPI · Uvicorn | `[api]` |
| Excel and Word | openpyxl · python-docx · defusedxml | `[office]` |
| PDF | pypdf · PDFium · ReportLab · Pillow · fpdf2 · HarfBuzz | `[pdf]`, Python 3.11+ |

Without the models, Cloakix still runs on rules alone. Names are then found only after titles
such as `الدكتور` or `Dr.`, after relatives and staff (`ابني`, `موظف`) and in sign-offs. [How it works →](docs/how-it-works.md)

## Performance

Measured with the Docker image on a laptop CPU (no GPU), on 750 synthetic Arabic, English and
mixed comments:

| | |
|---|---|
| Identifiers masked | **99.3%** (phones, IDs, cards, IBANs, emails, MRNs, cities, dates: 100%) |
| Clean comments wrongly changed | **0 of 150** |
| Latency per request | ~45 ms typical, under 100 ms for 95% of requests |
| Memory | ~700 MB per container |

The six opt-in languages are measured separately in the [multilingual benchmarks](benchmarks/README.md).
Results on synthetic data are a starting point. Always evaluate on a sample of your own data.

## Documentation

| | |
|---|---|
| [Usage](docs/usage.md) | Options, operators, known values, CLI, offline models |
| [More languages](docs/multilingual.md) | Six opt-in language packs and the optional shared model |
| [Urdu and Pakistan](docs/urdu-pakistan.md) | Urdu cues, CNIC, Pakistani phones and cities |
| [Custom packs](docs/custom-packs.md) | Add your own identifiers without changing Cloakix |
| [REST API](docs/api.md) | Endpoints, Docker, configuration |
| [Experimental privacy gateway](docs/gateway.md) | Try local chat with masked messages and optional one-time restoration |
| [Local files and batches](docs/documents.md) | TXT, CSV, JSON, JSON Lines, XLSX, DOCX, PDF and optional multilingual OCR |
| [Phase 4 checks](docs/phase-4-validation.md) | Playground, architecture, package checks and [dependency review](docs/phase-4-security-review.md) |
| [Supported identifiers](docs/entities.md) | Every type and its validation rule |
| [How it works](docs/how-it-works.md) | Normalization, scoring, merging |
| [Extending](docs/extending.md) | Add a country, language or industry in one file |
| [Benchmarks](benchmarks/README.md) | Datasets, results and how to reproduce them |

## Limitations

Cloakix reduces risk but cannot guarantee that every identifier is found. Keep a human review
step for public releases. Masked text that can be linked back to a person is *pseudonymized*,
not anonymized, under GDPR, Saudi PDPL and similar laws. The six extra languages, the Pakistan
pack, file masking and the gateway are experimental. Test them on your own data first.

## Contributing

Contributions are welcome, especially new countries, languages and identifier formats. See
[CONTRIBUTING.md](CONTRIBUTING.md). Never include real personal data. Report security issues
privately via [SECURITY.md](SECURITY.md).

## License

[Apache-2.0](LICENSE). The NER models are downloaded separately and keep their own licenses
([NOTICE](NOTICE)).
