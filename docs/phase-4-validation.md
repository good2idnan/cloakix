# Phase 4 local verification

17 December 2026 · Windows, Python 3.12.11, CPU · Unreleased work based on
`f156d19`. The checkout still reports version 0.2.0. These checks use synthetic
inputs. They do not establish detection accuracy on customer documents.

## Local playground

From the checkout on Python 3.11+, prepare the local models before starting.

```shell
python -m pip install -e ".[api,office,pdf,ner]"
cloakix download-models --languages ar,en,ur,hi,fr,de,es --multilingual-ner
cloakix playground
```

Open [127.0.0.1:8077](http://127.0.0.1:8077).
Use `--port` to select a different local port. In **Documents**, select
**Try a sample batch** and **Mask files**. Compare the two text previews,
then download one copy or the ZIP. See [limits and OCR setup](documents.md#playground).
In **Text**, pick an example, choose
redaction, numbered tags or types, and press **Mask text** or **Ctrl+Enter**.

**Auto** enables all the language packs. **Arabic + English** limits detection
to those packs. The English BERT and Arabic CAMeLBERT checkpoints handle their
respective languages. Urdu, Roman Urdu, Hindi, French, German and Spanish use
one shared experimental multilingual DistilBERT checkpoint alongside their rules.
Accuracy varies by language and context.

**Cached** means the pinned files are present. The first AI scan loads the
selected models. A failed load stops the scan. If the full set is unavailable
at startup, the browser selects **Rules Only**. To use a subset, select a
language with a cached model and switch to **AI + Rules**. For a lightweight
setup omit the NER extra and the download command. The local JSON endpoints
default to rules when the caller omits `mode`.

Both tabs share detection settings. Changing them clears previous results.
The text tab accepts up to 20,000 characters. It returns masked text and counts.
It has no history, external endpoint setting or persistent browser store.
Avoid real personal data. Undetected text can remain in the result. **Clear**
removes the current input and result. Clipboard copies are outside the app.

The sibling UI had no separate license file. The packaged implementation
uses this repository's mark and new UI code. Browser checks covered desktop
and phone layouts, all eight examples, clearing input and keyboard masking.
The test observed only loopback requests.

## Document playground checks

On 21 December 2026 the Windows Python 3.12.11 offline run passed 711 tests
with 95% statement coverage. One known Arabic name remained an expected
failure. Ruff, mypy and Node syntax checks passed. These results cover the
document playground changes after the initial Phase 4 merge.

All three cached models loaded offline. English, Arabic and Roman Urdu
samples yielded matching tags on the text and file endpoints. Regression
tests cover category selection, overlapping date and number matches,
tag numbering across files, credential blocking and model load failures.
The [text](assets/playground-text.png) and [document](assets/playground-documents.png)
screenshots show real local runs with synthetic inputs.

Chrome ran all eight examples with individual language profiles and
automatic detection for the mixed-language batch. Desktop and 375 px
viewport checks covered the sample flow,
file picker, drag and drop, previews, clearing, progress and downloads.
The mixed batch contained one of each supported type and malformed JSON.
The seven successful outputs had generated names. The ZIP passed its CRC
check and the Word and Excel copies reopened with masked values. The failed
file was absent. The browser used loopback requests only.

Seven synthetic scans paired a short phrase with a Latin email address.
Single-language recognition sometimes misread the email. Adding the English
pack to each non-English run allowed all seven fixtures to mask it. Rendered
Arabic, Urdu and Hindi outputs were inspected. This small check does not
measure general OCR accuracy or detection recall. See [formatting limits](documents.md#formatting).

## Word and PDF files from real programs

On 23 December 2026, version 0.3.2 was tested on 55 Word files and 69 PDFs
that Microsoft Word, Edge and Chrome had saved. The text was made up. The files had
letters, forms and lists in English and Arabic, with headers, footnotes,
columns, merged cells, wrapped values and pictures. Each file ran with and
without formatting and with and without the AI models.

- All Word files and 67 PDFs were masked. The two PDFs with sideways text were
  refused on purpose.
- With the AI models none of the test names, numbers or addresses stayed. With
  rules only, plain names without a title or label stayed.
- The AI models also masked a few ordinary cells, such as `BMI` and `Panadol`.
- Two decorative Arabic fonts, Aldhabi and Urdu Typesetting, were refused.
  Twelve common fonts worked.

These files are not in the repository because Word stores the author's name in
them. The tests build their own files.

## Data flow

```mermaid
flowchart LR
    Input[Local file or bounded batch] --> Reader[Format reader]
    Reader --> Policy[Local gateway input policy]
    Policy -->|Block| Stop[Withhold this file]
    Policy -->|Mask| Copy[New document or filtered records]
    Copy --> Verify[Format checks and cancellation]
    Verify --> Publish[Publish to a new path]
    Browser[Loopback browser] --> App[Playground rules]
    App --> Display[Masked text and counts]
    Browser --> Reader
    Verify --> Previews[Text previews and masked file in browser]
    Previews --> Download[Single file or ZIP]
```

See the [file and batch SDK](documents.md#python) for using custom policies,
the [REST API](api.md) for text endpoints and the [pack recipe](custom-packs.md)
for adding a staff badge detector. The staff badge example also works in files.
After building `masker` from that recipe, run the following in a private,
empty test directory.

```python
from pathlib import Path
from cloakix.documents import mask_file
from cloakix.gateway import Policy

Path("badge.txt").write_text("badge B1234", encoding="utf8")
mask_file("badge.txt", "copy.txt", policy=Policy(masker))
assert Path("copy.txt").read_text(encoding="utf8") == "badge [REDACTED]"
```

For a local API example, start the playground and send synthetic text.

```sh
curl http://127.0.0.1:8077/api/mask -H "Content-Type: application/json" \
  -d '{"text":"Email nora@example.org","operator":"redact"}'
```

Expected result is `{"masked_text":"Email [REDACTED]","counts":{"EMAIL":1}}`.
Use the regular REST service for applications. Its response contract differs.

## Reproduce the checks

Use Python 3.12, Node.js and local Tesseract. Install the seven
[OCR packs and fonts](documents.md#pdf-and-opt-in-ocr) for full coverage. Install
the following in a fresh environment. Provision the optional models before
disconnecting. The two model commands need access to the model host on
first use.

```sh
python -m pip install -e ".[dev,office,pdf,ner,providers,vault,frameworks]" hatchling uv
cloakix download-models
cloakix download-models --languages ur,hi,fr,de,es --multilingual-ner
```

Set `HF_HUB_OFFLINE=1`, `HF_HUB_DISABLE_TELEMETRY=1`, `LANGSMITH_TRACING=false`
and `LANGCHAIN_TRACING_V2=false` before the offline run.

```sh
python -m pytest -o addopts= --cov=cloakix -q
python -m benchmarks.document_memory
ruff check .
ruff format --check .
mypy
node --check src/cloakix/playground/static/app.js
node --check src/cloakix/playground/static/documents.js
python scripts/check_release.py
```

| Check | Local result |
|---|---|
| Full suite including cached models | 680 passed, one expected failure for the rare Arabic name يقين, 95% statement coverage |
| Python 3.10 core and compatible extras | 607 passed, 10 skipped, 60 model cases deselected |
| Clean Python 3.11 gateway environment | 108 passed, with the framework clients installed and orjson absent |
| Core file tests | 34 passed |
| Office, PDF and batch | 13 passed, including local English OCR, ZIP part inspection, PDF extraction and rendered pixel comparisons |
| Playground | 10 passed |
| CSV memory | 8,192 records, 33,870,612 input bytes and 221,701 peak traced bytes after warmup. See [limits](documents.md#reproduce-the-checks). |
| Packaging | Clean offline installs from the wheel and a wheel rebuilt from the source distribution |
| Prepared optional dependencies | The installed wheel passed all 57 document and playground tests offline in a fresh environment. |
| Offline container | The [read-only API test](../scripts/check_image.py) passed with both pinned models, API-key checks and native extension loading. |

The file and playground rows are subsets of the full suite. Optional
tests skip when a required library or OCR executable is missing. For the
wheel check, prepare a local package cache with the Office, PDF, API and
test dependencies. In a new virtual environment install the local wheel
with those extras, `httpx2`, `reportlab` and `pytest` using `uv pip install --offline`.
Run `python -I -m pytest -q tests/test_documents.py tests/test_document_batch.py tests/test_office.py tests/test_word.py tests/test_pdf.py tests/test_pdf_pages.py tests/test_playground.py`
to exercise the installed package.

## Pull request checks

On 21 December 2026, [PR #1](https://github.com/good2idnan/cloakix/pull/1)
merged into `main` as `0afb0d3`. Its files matched the tested commit `0b4697f`.
On Windows, 621 tests passed with the document and gateway extras. A separate
offline model run passed 59 tests with one expected failure for the rare
Arabic name يقين. Lint, formatting, type checks, JavaScript syntax and both
offline package installs passed.

The hosted CI jobs have not run these checks yet, so hosted verification
remains open.

### Local workflow runs on 17 December

After pinning Node 24 actions and installing Starlette's recommended test
client, all 12 jobs passed locally from the pushed workflow commit `e204153`.
The Windows matrix used Python 3.10.22, 3.11.14, 3.12.11 and 3.13.12.
The Ubuntu matrix ran in Ubuntu 26.04 with Python 3.12.16 for lint, document
and gateway jobs and Python 3.10.22–3.13.18 for the core matrix. Both document
jobs passed, including OCR, Node syntax and offline release packaging. The
Ubuntu gateway job passed 108 tests. Core jobs passed 602 tests each, with
11 skips and 60 model tests deselected. The Windows 3.10 test emitted one
FastAPI OpenTelemetry deprecation warning.

These local runs exercise the workflow commands and Windows or Linux behavior.
They cannot verify GitHub's runner provisioning, permissions or execution of
the pinned actions themselves.

Both workflow files passed actionlint. The workflows pin checkout and
setup-python versions that use Node 24 following [GitHub's Node 20 retirement](https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/).
The development extra installs httpx2 for Starlette's test client. The
provider adapter still uses httpx.

## Release checks

[The rehearsal](../scripts/check_release.py) builds the wheel and source
archive, signs their digests with a disposable Ed25519 key, rereads the
staged artifacts, compares all files in both wheels and checks license
metadata. Two separate virtual environments install from local directories
with hash checks and no package index. Smoke checks use isolated Python to
exercise rules, file masking and packaged UI assets. Inspect
`dist/rehearsal/inventory.json` for the artifact digests, package version,
license files, dependency requirements and wheel contents. The local
signature establishes no publisher identity. Never publish the rehearsal
directory.

The [manual workflow](../.github/workflows/release-checks.yml) audits the
full dependency graph, builds the API image and checks it offline. It does
not push an image or distribute packages. The [17 December review](phase-4-security-review.md)
supersedes the baseline below. The new universal audit had zero matches
across 125 packages. The final image had 45 Debian package matches, including
zero high or critical matches, and zero Python package findings.
Local scan results are time-bound.

### 16 December baseline

- The universal `uv audit` resolution matched 48 advisories across 158 packages.
  44 involved `filelock` 4.1.0 in the Python 3.10 resolution. Four involved
  `orjson` 3.13.0 from the optional framework stack, with no fixed version
  listed by the scanner.
- A separate resolution with `requires-python = "==3.12.*"` in a temporary
  copy of `pyproject.toml` and `uv audit --no-extra frameworks --no-extra dev`
  found zero matches across 81 packages. It selected Pillow 13.0.0 and
  filelock 4.6.1. The PDF extra requires Python 3.11+. Resolution may change
  as new versions become available.
- The first Trivy scan identified 60 Debian package findings with available
  fixes and three associated with a bundled setuptools entry. The first
  update applied available Debian upgrades and removed pip after installation.
- The offline Trivy 0.77.0 rescan of image `f7676efa8375` found zero Python
  package findings. Debian findings fell from 257 to 197 across 87 packages.
  Of the remaining findings, 49 were high, 60 medium, 68 low and 20 unknown.
  No fixed version was listed for these entries. Counts are package matches,
  not unique vulnerabilities. This prompted the subsequent runtime review.

Hosted CI, independent review of remaining advisories and a signed or trusted
staging-index test remain open. Before release, choose a new version, approve
the artifacts and publishing identity, run the hosted checks and verify a
clean install from the staging index. No release was uploaded.

## Component review

The wheel includes Cloakix code, local UI assets and the vocabulary described
in [NOTICE](../NOTICE). Models and third-party Python packages are separate.
The default API image includes the two models whose licenses ship in
[licenses](../licenses). The pinned revisions are recorded in
[Arabic](../src/cloakix/languages/ar.py) and [English](../src/cloakix/languages/en.py).
The shared multilingual model is a separate opt-in download.

| Local optional component | Version | License metadata reviewed |
|---|---|---|
| [openpyxl](https://openpyxl.readthedocs.io/en/stable/tutorial.html), python-docx | 3.1.5, 1.2.0 | MIT |
| defusedxml, lxml | 0.7.1, 6.2.1 | PSFL, BSD-3-Clause |
| [pypdf](https://pypdf.readthedocs.io/en/stable/user/extract-text.html) | 7.4.2 | BSD-3-Clause |
| [fpdf2](https://py-pdf.github.io/fpdf2/), fontTools | 2.9.0, 4.69.1 | LGPL-3.0-only, MIT |
| uharfbuzz | 0.57.0 | Apache-2.0 |
| [pypdfium2](https://pypdfium2.readthedocs.io/en/stable/python_api.html) | 5.15.2 | BSD-3-Clause, Apache-2.0 and bundled dependency notices |
| Pillow | 13.0.0 | MIT-CMU |

[Local Tesseract](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html)
and its language data are installed separately. Review native binaries,
language data and their notices before redistributing any optional bundle.
