# Mask local files

The Phase 4 pilot adds `cloakix file` and `cloakix.documents.mask_file`.
Run `python -m pip install -e .` from a checkout that includes this feature.
The default profile uses local English and Arabic rules, GCC and Egypt
formats and healthcare labels. No API server or LLM is required.

Use UTF-8 for plain text and data files. Choose a **new destination** with
the same extension for every format. Start with
a synthetic copy and inspect the output before sharing it. The CLI prints
counts on success and returns a nonzero exit code on failure.

## Choose the fields

```shell
cloakix file notes.txt masked.txt --languages ar,en,ur,hi --regions gcc,eg,pk
cloakix file visits.csv masked.csv --redact account --scan notes
cloakix file cases.json masked.json --redact "/patients/*/id" --scan "/patients/*/notes"
cloakix file events.jsonl masked.jsonl --scan "/text" --link
```

For CSV and JSON, **with no selectors** the default is to scan all text values. CSV headers,
JSON keys, numbers, booleans and nulls pass through. Explicitly redact numeric
identifiers. **With any selector**, only the selected fields change. Other
fields pass through even if they contain personal data.

| Option | Effect |
|---|---|
| `--redact` | Replace a nonempty string with `[REDACTED]` before detection. A selected JSON number, boolean, object or array becomes `null`. Empty strings and nulls remain empty. |
| `--scan` | Apply the gateway input policy to a string. A block decision stops the file. Detected spans become `[REDACTED]` by default. Explicitly scanning a non-null, non-string JSON value fails. |
| `--link` | Give identical detected text the same pseudonym within one file using an ephemeral HMAC key. Repetition remains observable. Explicit redaction still wins. No restore mapping is created. |

Repeat selectors for multiple fields. Every selector must match somewhere in
the file. Conflicting selections fail. The CLI also accepts `--languages`,
`--regions`, `--domains`, and optional `--ner` or `--multilingual-ner`.
Optional models can download on first use. Prepare their assets before
running offline.

## Format boundaries

- **TXT** processes one physical line at a time and preserves its line ending.
  Use one logical record per line. Detection does not combine separate lines,
  CSV cells or JSON values. Split identifiers can go undetected.
- **CSV** expects comma-separated records with a header of unique, nonempty
  names. Use exact column names, including case. Quoted commas, quotes and
  embedded newlines are supported. The writer can change quoting and record
  endings while preserving cell values. Headers pass through. Treat spreadsheet
  formulas in untrusted input as untrusted in the output.
- **JSON** uses slash-separated pointers. For example, `/patients/0/name`
  targets the first patient. Use `*` at an array level to select every
  element. Escape a literal slash as `~1` and a tilde as `~0`. Keys are
  case-sensitive. The writer can change whitespace, escaping and numeric
  spelling. Duplicate keys and numbers that would lose decimal precision fail.
- **JSON Lines** uses the same pointers relative to each line. Include one
  complete JSON value per line. Use this format for large exports.

The pilot limits each TXT line, logical CSV record or JSONL line to 65,536
characters including line endings. Oversized records fail as a unit. Ordinary
JSON is read as a single document capped at 4,194,304 characters. Scanned
strings are limited to 65,536 characters and selector depth to 64. A leading
UTF-8 byte order mark is preserved.

## Excel and Word

Install `python -m pip install -e ".[office]"`. Use `.xlsx` and `.docx`
files. Older Office formats and macro-enabled extensions are unsupported.

```shell
cloakix file visits.xlsx protected.xlsx
cloakix file notes.docx protected.docx --languages ar,en,ur,hi --regions gcc,eg,pk
```

The writer builds a fresh copy. Keep the original in a private location.
Check both the masking and the information lost in conversion.

| Format | What the copy contains | What changes |
|---|---|---|
| XLSX | Scanned cell values on visible, hidden and very hidden sheets. Sheet visibility is retained. | Sheets become `Sheet1`, `Sheet2` and so on. Formulas, cached results and errors become redactions. Hyperlinks, comments, printed headers and footers, properties and styling are dropped. Previously hidden rows or columns can become visible. |
| DOCX | One section of paragraphs, rectangular tables and plain header/footer text. Text split across runs is joined before masking. | Insertions become ordinary text. Deleted revisions, comments, direct hidden runs and original properties are dropped. Field paragraphs are replaced in full. Multiple sections, nested or merged tables and fields spanning paragraphs are unsupported. |

Do not rely on styles or visibility to hide values. Check the contents of
every sheet and table. Scanning does not join adjacent cells or paragraphs.
The Office and PDF readers accept up to 16 MiB each and reject field
selectors. Office archives are limited to 1,024 parts, 8 MiB per part and
32 MiB expanded. Workbooks allow up to 64 sheets and 100,000 cells across
declared sheet ranges. Word tables allow up to 5,000 cells each. These
limits do not bound the total memory of third-party parsers.

## PDF and opt-in OCR

Use Python 3.11+ and `python -m pip install -e ".[pdf]"`. The supported
subset is simple, upright, single-column Latin text that fits the output
page. The broader language support for text files does not carry over to
PDF output. For scans, install Tesseract separately with English data and
make the executable available on a trusted PATH.

```shell
cloakix file letter.pdf protected.pdf
cloakix file scan.pdf transcript.pdf --ocr
```

```python
from cloakix.documents.pdf import inspect_pdf

info = inspect_pdf("letter.pdf")
print(info.pages, info.metadata_fields, info.annotations, info.attachments, info.images)
```

The inventory describes top-level structures and page resources. It is
not a complete forensic analysis. The reader compares extracted digital text
with PDFium, masks the text and writes a **new text-only PDF**. It extracts
the output again to verify the expected text. Source objects, graphics,
original fonts and metadata are discarded. Unsupported glyphs, inconsistent
extraction, attachments, annotations, forms and complex layouts can stop
the conversion. Limits include 50 pages, 1,200 points per input dimension
and 50 lines of up to 528 points each in 11-point Helvetica per output page.

Scans are rejected by default. With `--ocr`, a simple single-image page
can be transcribed locally using English Tesseract with a 45-second timeout
per page. The output omits the original image. OCR may misread a character
and leave an identifier undetected. Compare every page against its original
and review the full transcript before sharing. Reject mixed text/image
layouts and use a separate process for non-English scans.

## Directory jobs

```shell
cloakix batch incoming protected --workers 2 --retries 1
cloakix batch csv-input csv-output --redact account --scan notes
```

```python
from threading import Event
from cloakix.documents.batch import mask_directory

stop = Event()
report = mask_directory("incoming", "protected", workers=2, retries=1, cancel=stop)
print(report.completed, report.skipped, report.failures, report.cancelled)
```

- Use a trusted input folder and a separate private destination outside it.
  Directories, symlinks and unknown extensions are skipped. **Original filenames
  are retained** and may identify people. Review names separately.
- The CLI uses local rules. Set languages and regions as needed. Run selectors
  only on folders with compatible schemas. The SDK accepts a `policy_factory`
  that returns a fresh gateway policy for each attempt.
- Choose 1–8 workers and 0–3 retries. At most one file is queued or running per
  worker. Only file I/O errors are retried with backoff. Start with one worker
  for Office, PDF or OCR. Memory use grows with concurrent files. PDFium calls
  are serialized inside a process.
- Call `stop.set()` from another thread to stop scheduling and cancel work at
  the next checkpoint. An active parser or OCR call can take time to return.
  Publication is atomic per file. Completed outputs stay in place if another
  file fails. Reruns refuse existing names. Use an empty destination for a
  fresh run. The CLI returns a failure code for failed or cancelled jobs.
- Keep logs to aggregate counts, avoid storing input and review skipped and
  failed counts. Use an isolated account with restricted network, memory,
  CPU time, temporary storage and output permissions. These commands are for
  local use. The REST service does not accept document uploads.

## Python

```python
from cloakix import Masker
from cloakix.documents import FilePolicy, mask_file
from cloakix.gateway import Policy, Rule

detector = Masker(ner=False, languages=["en", "ur"], regions=["pk"])
result = mask_file(
    "visits.csv",
    "protected.csv",
    fields=FilePolicy(redact=("account",), scan=("notes",)),
    policy=Policy(detector, inbound={"NATIONAL_ID": Rule("block")}),
)
print(result.records, result.replacements)
```

For example, an account field containing `customer-A` becomes `[REDACTED]`
even if it has no recognizable identifier. A note containing
`Email nora@example.org` becomes `Email [REDACTED]`. If a scanned note
triggers the national ID rule, the entire output is withheld.

The SDK accepts a `threading.Event` as `cancel=`. It checks for cancellation
between records, before scans and before publication. A `DocumentError`
carries a fixed reason such as `missing_selector`, `policy_blocked` or
`output_exists`. Use a private destination directory. A temporary file in
that directory holds the processed contents until completion. Normal failures
remove it. Abrupt process termination may leave a temporary file. Publication
uses a non-overwriting rename on Windows and a hard link on POSIX.

## Reproduce the checks

```shell
python -m pytest -q tests/test_documents.py tests/test_document_batch.py tests/test_office.py tests/test_pdf.py
python -m benchmarks.document_memory
```

The [CSV benchmark](../benchmarks/document_memory.py) writes synthetic rows
with a 4,096-character unselected field, a fully redacted ID and a distinct
email in scanned text. It checks all output rows, ordering and field values.
The Windows Python 3.12 run measured the following incremental Python
allocations with `tracemalloc` after detector warmup.

| Rows | Input bytes | Peak traced bytes |
|---:|---:|---:|
| 512 | 2,115,276 | 230,983 |
| 8,192 | 33,870,612 | 221,701 |

The test allows up to 2 MiB of peak growth. These measurements exclude process
startup and native model memory. They describe this workload only.
