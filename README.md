<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/good2idnan/cloakix/main/docs/assets/cloakix-dark.png">
    <img src="https://raw.githubusercontent.com/good2idnan/cloakix/main/docs/assets/cloakix-light.png" width="246" alt="Cloakix">
  </picture>
</h1>

**Mask personal data locally before sending text to an LLM, database or log.**

[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/good2idnan/cloakix/blob/main/LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB.svg?logo=python&logoColor=white)](https://github.com/good2idnan/cloakix/blob/main/pyproject.toml)
[![Status](https://img.shields.io/badge/status-alpha-orange.svg)](#limitations)
[![Docker](https://img.shields.io/badge/docker-ready-2496ED.svg?logo=docker&logoColor=white)](https://github.com/good2idnan/cloakix/blob/main/docs/api.md)
[![Languages](https://img.shields.io/badge/languages-2%20default%20%2B%206%20experimental-413983.svg)](https://github.com/good2idnan/cloakix/blob/main/docs/multilingual.md)

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="https://raw.githubusercontent.com/good2idnan/cloakix/main/docs/assets/demo-still.png">
  <img src="https://raw.githubusercontent.com/good2idnan/cloakix/main/docs/assets/demo.gif" alt="Cloakix masks names, phone numbers, IDs, medical record numbers and emails in Arabic, English and six more languages, redacts CSV columns with the cloakix file command, masks LLM prompts and restores the reply once, and runs as a REST API in Docker." width="896">
</picture>

[Full HD demo (MP4, 24 seconds)](https://raw.githubusercontent.com/good2idnan/cloakix/main/docs/assets/demo.mp4)

[Quick start](#quick-start) · [What it detects](#what-it-detects) · [REST API](https://github.com/good2idnan/cloakix/blob/main/docs/api.md) · [Docs](#documentation) · [Changelog](https://github.com/good2idnan/cloakix/blob/main/CHANGELOG.md)

</div>

---

Cloakix finds personal identifiers (names, phone numbers, national IDs, payment cards, IBANs,
medical record numbers and more) and replaces them with safe tags such as `<PERSON_1>`.
It is built for **Arabic, English and mixed text**, with validated formats for the **Gulf (GCC)
and Egypt**.

Experimental: [six more languages](https://github.com/good2idnan/cloakix/blob/main/docs/multilingual.md)
(Urdu, Roman Urdu, Hindi, French, German, Spanish), a
[Pakistan pack](https://github.com/good2idnan/cloakix/blob/main/docs/urdu-pakistan.md),
[Excel, Word and PDF copies](https://github.com/good2idnan/cloakix/blob/main/docs/documents.md) and an
[LLM privacy gateway](https://github.com/good2idnan/cloakix/blob/main/docs/gateway.md).
Add your own identifiers with [custom packs](https://github.com/good2idnan/cloakix/blob/main/docs/custom-packs.md).

## Why Cloakix

- **Arabic-first.** Arabic-Indic digits (`٠٥٥…`), hidden Unicode characters, diacritics,
  attached prefixes (`للدكتور`, `ورقم`) and Arabic and English in one sentence.
- **Validated formats.** Phones, IBANs, payment cards and most national IDs are checked with
  check digits or structure rules, not just matched with a pattern.
- **Context-aware.** Numbers with no fixed format, such as file, order or account numbers, are
  found from nearby words like `MRN`, `رقم الملف` or `حساب`.
- **Runs locally.** The rules have no dependencies and work offline. Optional AI models run on
  your machine.
- **Fits any stack.** Python library, CLI for text and files, REST API, Docker image and a
  local playground.

## Quick start

| Install | What you get |
|---|---|
| `pip install cloakix` | Rules only, no dependencies. Masks text, TXT, CSV and JSON |
| `pip install "cloakix[ner]"` | **Recommended.** Adds local AI models that find names without titles |
| `pip install "cloakix[office,pdf]"` | Adds Word, Excel and PDF files |
| `pip install "cloakix[api]"` | Adds the REST API and the local playground |

Rules find names mainly after titles such as `Dr.` or `الدكتور` and form labels such as
`Patient name:`. The AI models and PDF files need Python 3.11+. Everything else runs on 3.10+.
Combine extras in one command, for example `pip install "cloakix[ner,office,pdf]"`.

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

This example uses `cloakix[ner]`. The models (~870 MB) download on first use. `Masker(ner=True)`
stops with an error if they cannot load, instead of continuing with rules only.

**Files and folders** (experimental)

```bash
pip install "cloakix[ner,office,pdf]"   # adds AI models, Word, Excel and PDF
cloakix file visits.csv masked.csv --redact account --scan notes
cloakix file notes.docx masked.docx --ner
cloakix file letter.pdf masked.pdf --ner --preserve-formatting
cloakix batch incoming protected --ner
```

- Each command saves a new masked copy. It never changes the original or overwrites a file.
- Batch copies keep the original filenames, which are not masked. Rename any file named after a
  person.
- The CSV command replaces every account value, scans the notes and keeps other columns unchanged.
- `--preserve-formatting` keeps the layout of Word, Excel and PDF files. Pictures are left out.
- A file that cannot be copied safely is refused with a reason, never partly masked.
- File commands use rules only unless you add `--ner`. Scanned PDFs also need
  [Tesseract](https://github.com/good2idnan/cloakix/blob/main/docs/documents.md#pdf-and-opt-in-ocr).

Review every output before sharing it.

**Local playground**

```bash
pip install "cloakix[api,office,pdf,ner]"
cloakix download-models --languages ar,en,ur,hi,fr,de,es --multilingual-ner
cloakix playground
```

Open [127.0.0.1:8077](http://127.0.0.1:8077) to mask text or drop in documents and compare each
original with its masked copy. Everything stays on your machine. See the
[walkthrough](https://github.com/good2idnan/cloakix/blob/main/docs/phase-4-validation.md#local-playground).

<img src="https://raw.githubusercontent.com/good2idnan/cloakix/main/docs/assets/playground-text.png" width="49%" align="top" alt="Text playground masking English and Arabic names, a location, a date, an email and a phone number"> <img src="https://raw.githubusercontent.com/good2idnan/cloakix/main/docs/assets/playground-documents.png" width="49%" align="top" alt="Document playground showing two completed files, category counts, previews and downloads">

**REST API in Docker**

```bash
git clone https://github.com/good2idnan/cloakix.git && cd cloakix
docker build -t cloakix .
export CLOAKIX_API_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
docker run -d -p 127.0.0.1:8000:8000 -e CLOAKIX_API_KEY cloakix
curl localhost:8000/v1/mask -H "X-API-Key: $CLOAKIX_API_KEY" -H "Content-Type: application/json" \
     -d '{"text": "Call me on +971 50 123 4567"}'
# {"masked_text": "Call me on <PHONE_1>", "entities": [...]}
```

The server refuses to listen beyond localhost without `CLOAKIX_API_KEY`. See the
[API guide](https://github.com/good2idnan/cloakix/blob/main/docs/api.md).

## Examples

<!-- PyPI drops the dir attribute, so the marks &#x2067; and &#x2069; keep Arabic right-to-left there. -->

<table>
<tr><th>Domain</th><th>Input</th><th>Output</th></tr>
<tr>
<td>Support</td>
<td>Hi, I'm Daniel Brooks. My order #A-559821 never arrived, email daniel.b@example.com</td>
<td>Hi, I'm <code>&lt;PERSON_1&gt;</code>. My order #<code>&lt;REFERENCE_NUMBER_1&gt;</code> never arrived, email <code>&lt;EMAIL_1&gt;</code></td>
</tr>
<tr>
<td>Banking</td>
<td dir="rtl" align="right">&#x2067;أرجو تحويل المبلغ إلى الآيبان SA03 8000 0000 6080 1016 7519 باسم فيصل العنزي&#x2069;</td>
<td dir="rtl" align="right">&#x2067;أرجو تحويل المبلغ إلى الآيبان <code dir="ltr">&lt;IBAN_1&gt;</code> باسم <code dir="ltr">&lt;PERSON_1&gt;</code>&#x2069;</td>
</tr>
<tr>
<td>Government</td>
<td dir="rtl" align="right">&#x2067;الرقم القومي 29001010112345 وموبايلي 01012345678&#x2069;</td>
<td dir="rtl" align="right">&#x2067;الرقم القومي <code dir="ltr">&lt;NATIONAL_ID_1&gt;</code> وموبايلي <code dir="ltr">&lt;PHONE_1&gt;</code>&#x2069;</td>
</tr>
<tr>
<td>Healthcare</td>
<td dir="rtl" align="right">&#x2067;الدكتور خالد الحربي كان ممتاز، جوالي ٠٥٥١٢٣٤٥٦٧ ورقم الملف 778812&#x2069;</td>
<td dir="rtl" align="right">&#x2067;الدكتور <code dir="ltr">&lt;PERSON_1&gt;</code> كان ممتاز، جوالي <code dir="ltr">&lt;PHONE_1&gt;</code> ورقم الملف <code dir="ltr">&lt;MRN_1&gt;</code>&#x2069;</td>
</tr>
</table>

Replace with tags (`<PERSON_1>`), types (`<PERSON>`), `[REDACTED]`, partial masks (`******4567`)
or stable keyed hashes. See the [usage guide](https://github.com/good2idnan/cloakix/blob/main/docs/usage.md).

## What it detects

| Category | Identifiers |
|---|---|
| **People** | Names in Arabic and English, with or without titles · royal and public figures as their own type · Urdu, Roman Urdu, Hindi, French, German and Spanish (opt-in) |
| **Contact** | Phone numbers (GCC, Egypt, Pakistan opt-in, international), email, URL, social handles, IP addresses |
| **Government IDs** | Saudi ID and Iqama · Emirates ID · Qatar QID · Kuwait Civil ID · Bahrain CPR · Oman Civil No. · Egyptian National ID · Pakistan CNIC and NICOP (opt-in) · passports |
| **Financial** | Payment cards (Luhn) · IBAN (mod-97) · bank accounts · reference/order numbers |
| **Healthcare** | Medical record numbers · insurance numbers |
| **Other** | Dates (Gregorian and Hijri) · addresses and P.O. boxes · cities · any other long number |

Full list with validation rules: [docs/entities.md](https://github.com/good2idnan/cloakix/blob/main/docs/entities.md).

## Under the hood

**Rules** find everything with a format (phones, IDs, cards, IBANs, emails, dates, cities and
numbers labelled by nearby words) and verify check digits. **AI models** find names and places,
which no pattern can describe.

| AI model | Finds | License |
|---|---|---|
| [CAMeLBERT-Mix NER](https://huggingface.co/CAMeL-Lab/bert-base-arabic-camelbert-mix-ner) by CAMeL Lab, NYU Abu Dhabi | Arabic names and places | Apache-2.0 |
| [BERT-base NER](https://huggingface.co/dslim/bert-base-NER) | English names and places | MIT |
| [DistilBERT multilingual NER](https://huggingface.co/Davlan/distilbert-base-multilingual-cased-ner-hrl) | Names in the six opt-in languages | AFL-3.0 |

Without the models, names are found only after titles (`Dr.`, `الدكتور`), form labels
(`Patient name:`, `اسم المريض:`), introductions (`my name is`), relatives and staff (`ابني`,
`موظف`) and in sign-offs.
[How it works →](https://github.com/good2idnan/cloakix/blob/main/docs/how-it-works.md)

## Performance

Accuracy of version 0.3.2 on 750 synthetic Arabic, English and mixed comments:

| Measure | With AI models (`[ner]`) | Rules only |
|---|---|---|
| All identifiers masked | **99.3%** | **90.2%** |
| Names | 97.9% | 69.2% |
| Phones, IDs, cards, IBANs, emails, MRNs and dates | 100% | 100% |
| Clean comments wrongly changed | 0 of 150 | 0 of 150 |

With the models, a request typically takes ~45 ms (under 100 ms for 95% of requests) and a
container uses ~700 MB, measured with the 0.1.1 Docker image on a laptop CPU without a GPU.

The six opt-in languages are measured separately in the
[multilingual benchmarks](https://github.com/good2idnan/cloakix/blob/main/benchmarks/README.md).
Results on synthetic data are a starting point. Always evaluate on a sample of your own data.

## Documentation

| Guide | What it covers |
|---|---|
| [Usage](https://github.com/good2idnan/cloakix/blob/main/docs/usage.md) | Options, operators, known values, CLI, offline models |
| [More languages](https://github.com/good2idnan/cloakix/blob/main/docs/multilingual.md) | Six opt-in language packs and the optional shared model |
| [Urdu and Pakistan](https://github.com/good2idnan/cloakix/blob/main/docs/urdu-pakistan.md) | Urdu cues, CNIC, Pakistani phones and cities |
| [Custom packs](https://github.com/good2idnan/cloakix/blob/main/docs/custom-packs.md) | Add your own identifiers without changing Cloakix |
| [REST API](https://github.com/good2idnan/cloakix/blob/main/docs/api.md) | Endpoints, Docker, API key, limits |
| [Privacy gateway](https://github.com/good2idnan/cloakix/blob/main/docs/gateway.md) | Experimental local chat with masked messages and one-time restoration |
| [Local files and batches](https://github.com/good2idnan/cloakix/blob/main/docs/documents.md) | TXT, CSV, JSON, JSON Lines, XLSX, DOCX, PDF and optional OCR |
| [Supported identifiers](https://github.com/good2idnan/cloakix/blob/main/docs/entities.md) | Every type and its validation rule |
| [How it works](https://github.com/good2idnan/cloakix/blob/main/docs/how-it-works.md) | Normalization, scoring, merging |
| [Extending](https://github.com/good2idnan/cloakix/blob/main/docs/extending.md) | Add a country, language or industry in one file |
| [Benchmarks](https://github.com/good2idnan/cloakix/blob/main/benchmarks/README.md) | Datasets, results and how to reproduce them |
| [Validation](https://github.com/good2idnan/cloakix/blob/main/docs/phase-4-validation.md) | Playground walkthrough, package checks and [dependency review](https://github.com/good2idnan/cloakix/blob/main/docs/phase-4-security-review.md) |
| [Roadmap](https://github.com/good2idnan/cloakix/blob/main/DEVELOPMENT_ROADMAP.md) | Four-phase plan and status |

## Limitations

Cloakix is **alpha** software. It reduces risk but cannot guarantee that every identifier is
found, so keep a human review step for public releases. Masked text that can be linked back to
a person is *pseudonymized*, not anonymized, under GDPR, Saudi PDPL and similar laws.

- The six extra languages, the Pakistan pack, file masking and the gateway are experimental.
  Test them on your own data first.
- PDFs with form fields, stamps, passwords, attachments or sideways text are refused, and so are
  Excel files with pictures, charts or saved printer settings. OCR can misread identifiers.
- In text files a value split across lines or by extra spaces, such as a wrapped email address,
  may be missed.

## Contributing

Contributions are welcome, especially new countries, languages and identifier formats. See
[CONTRIBUTING.md](https://github.com/good2idnan/cloakix/blob/main/CONTRIBUTING.md). Never include
real personal data. Report security issues privately via
[SECURITY.md](https://github.com/good2idnan/cloakix/blob/main/SECURITY.md).

## License

[Apache-2.0](https://github.com/good2idnan/cloakix/blob/main/LICENSE). The NER models are
downloaded separately and keep their own licenses
([NOTICE](https://github.com/good2idnan/cloakix/blob/main/NOTICE)).
