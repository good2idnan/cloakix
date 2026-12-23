# Mask local files

Use `cloakix file` or `cloakix.documents.mask_file`. Install with
`pip install cloakix`. Office and PDF files need the extras below.
The default profile uses local English and Arabic rules, GCC and Egypt
formats and healthcare labels. No API server or LLM is required.

Use UTF-8 for plain text and data files. Choose a **new destination** with
the same extension for every format. Start with
a synthetic copy and inspect the output before sharing it. The CLI prints
counts on success and returns a nonzero exit code on failure.

## Playground

Install `pip install "cloakix[api,office,pdf]"` on Python 3.11+ and
run `cloakix playground`. Open [Documents](http://127.0.0.1:8077) and drag
files into the drop area or choose **Browse files**. Try **Mask files** on
the sample batch first. The local server processes one file at a time.
For **AI + Rules**, also install the NER extra and
[cache the models](phase-4-validation.md#local-playground) before starting.
Choose the detection language separately from the OCR language. OCR reads
the characters on scanned pages. The selected rules and models then scan
the resulting text. Choose one OCR language per batch of scans.

**Categories** controls which detected identifiers to replace. A category
that you turn off can appear in clear text in the output. Each matched span
counts once under its winning category. Review **Left visible** for skipped
matches. Credential blocking and mandatory field redactions remain active.
Numbered tags reuse a number for matching values within a file and restart
in the next file. Counts cover the file even when the preview is shortened.

Select a row to compare the original and masked text. Previews show up to
12,000 characters per side. Office previews show scanned values, with generic
labels for formulas and fields. Scan previews show what OCR recognized.
Review the complete downloads against the originals. Unsupported files and
blocked credentials yield no download. Their rows say why, for example
*It has form fields. Print it to a new PDF first.* Retry failures separately
or choose **Download ZIP** for successful copies only. Output names such as
`masked-01.docx` follow the order files were added.

The browser accepts up to 20 files, 16 MiB each and 48 MiB total. Each
result is limited to 16 MiB and the browser keeps at most 64 MiB of results.
**Stop** cancels pending work. An active OCR or parser call can finish before
cancellation takes effect. **Clear files** drops the queue and previews.
Changing settings discards current results. Downloads remain on your machine.
The playground scans all text values. For field selection use the CLI below.

## Formatting

**Keep formatting where supported** is on in the playground. For `file` and
`batch`, pass `--preserve-formatting` or set `preserve_formatting=True` in
Python. Cloakix rebuilds the output from masked data.

- TXT retains line endings. CSV retains quoting and line endings. JSON and
  JSONL retain whitespace and number spelling when scanning without selectors.
- Word keeps page sizes, margins, standard headings, common alignment,
  emphasis, size, direct RGB text colors and column widths. A replacement
  takes the style of its first character. Tables get a grid. Custom styles,
  list bullets and numbers and exact pagination can change.
- Excel keeps column widths, row heights, basic font styles, solid RGB fills,
  alignment and built-in number formats. Custom format literals are excluded.
- PDF keeps the page size and the position, size, bold and italic style of
  each piece of text. Text is black and uses other fonts, so it can look
  narrower or smaller. OCR estimates line boxes. Pictures, colors, table
  borders and original fonts are left out. Without this option a PDF copy is
  plain text in reading order.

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

## Names in forms and tables

Rules find a name after a label such as `Patient name:`, `Doctor:` or
`اسم المريض:`. In Word and PDF files the label can also stand beside the name,
above it or at the top of its column. A plain `Name` or `الاسم` heads a column
of people only next to personal columns such as phone or age. The label itself
stays readable. Other plain names need `--ner`. Excel and CSV cells are read
one by one, so a column title does not help there.

## Excel and Word

Install `pip install "cloakix[office]"`. Use `.xlsx` and `.docx`
files. Older Office formats and macro-enabled extensions are unsupported.

```shell
cloakix file visits.xlsx protected.xlsx
cloakix file notes.docx protected.docx --languages ar,en,ur,hi --regions gcc,eg,pk
```

The writer builds a fresh copy. The table describes the default CLI behavior
without [formatting preservation](#formatting). Keep the original in a private location.
Check both the masking and the information lost in conversion.

| Format | What the copy contains | What changes |
|---|---|---|
| XLSX | Scanned cell values on visible, hidden and very hidden sheets. Sheet visibility is retained. | Sheets become `Sheet1`, `Sheet2` and so on. Formulas, cached results and errors become redactions. Hyperlinks, comments, printed headers and footers, properties and styling are dropped. Previously hidden rows or columns can become visible. |
| DOCX | All sections with their headers and footers, paragraphs, tables with merged or nested cells, text boxes, footnotes and endnotes. Page numbers keep counting. Text split across runs is joined before masking. | Text boxes follow the paragraph that holds them. Notes move to the end. Pictures and charts become `[PICTURE REMOVED]`. Insertions become ordinary text. Form and mail merge values become redactions. Deleted revisions and table rows, comments, direct hidden runs, link addresses and original properties are dropped. Text hidden by a style is kept and becomes visible. |

Files with a password are refused. So are Word files that import the text of
another file and workbooks with pictures, charts, macros or saved printer
settings.

Do not rely on styles or visibility to hide values. Check the contents of
every sheet and table. Scanning does not join adjacent cells or paragraphs.
The Office and PDF readers accept up to 16 MiB each and reject field
selectors. Office archives are limited to 1,024 parts, 8 MiB per part and
32 MiB expanded, using stored or deflated parts only. Pictures in Word files
do not count. Workbooks allow up to 64 sheets, 100,000 cells across the used
sheet ranges and 67 million characters of cell text, counting repeated text
each time. Sheet rows must be stored in order. Word files allow up to 5,000
cells per table and 100,000 in total. These limits do not bound the total
memory of third-party parsers.

## PDF and opt-in OCR

Use Python 3.11+ and `pip install "cloakix[pdf]"`. PDFs saved from Word or
a browser work, including tables, columns, headers, Arabic text and forms
in two languages. Each page is read as it looks:

- A value that continues on the next line, such as a long email address, is
  masked on both lines.
- Text that cannot be seen, such as white text or text under a box, is left out.
- Pictures become `[PICTURE REMOVED]` where there is room. Drawings, links,
  highlights, original fonts and metadata are left out.
- A second reader must find the same letters. The copy is also read again
  before it is saved and must show exactly the masked text.

A file that cannot be copied safely is refused with a reason:

| The PDF has | What to do |
|---|---|
| Form fields, added notes or stamps | Print it to a new PDF |
| A password, attached files or a script | Save a copy without them |
| Sideways, slanted or mirrored text | Turn the page upright first |
| Overlapping text, or digital text in Hindi or Urdu Nastaliq style | Use OCR and compare the result |
| More than 50 pages, or pages larger than A2 | Split it or print it smaller |

For scans, install Tesseract separately and add the required
[language packs](https://github.com/tesseract-ocr/tessdata_fast).
Cloakix runs the program named by `CLOAKIX_TESSERACT` (an absolute path),
otherwise the first `tesseract` in an absolute `PATH` folder, then the
standard Windows location. It never runs a copy from the current folder.
The playground lists installed packs. Use Tesseract's standard location,
place the packs in `share/tessdata` under the active Python environment,
or set `TESSDATA_PREFIX` to the directory containing the traineddata files.

| Language | Tesseract code |
|---|---|
| English and Latin-script Roman Urdu | `eng` |
| Arabic | `ara` |
| Urdu | `urd` |
| Hindi | `hin` |
| French | `fra` |
| German | `deu` |
| Spanish | `spa` |

Install English alongside the selected language to help read Latin email
addresses. Roman Urdu uses English character recognition and Urdu detection
rules. Include `ur` in CLI `--languages` for Roman Urdu. The SDK accepts
`ocr="ara"` and other listed codes. Configure the SDK detection policy
separately. CLI `--ocr-language` adds the corresponding language to detection.
For Arabic, Urdu and Hindi, provide fonts that support the script. Cloakix
looks for Arial, Nirmala UI and Segoe UI Symbol on Windows or Noto and DejaVu
on Linux. Set `CLOAKIX_FONT_ARABIC`, `CLOAKIX_FONT_HINDI`,
`CLOAKIX_FONT_LATIN` or `CLOAKIX_FONT_SYMBOLS` to trusted local font paths to
override these choices or on other systems. A letter without a font stops the
file. A symbol without one becomes `•`.

```shell
cloakix file letter.pdf protected.pdf
cloakix file scan.pdf transcript.pdf --ocr
cloakix file scan.pdf protected.pdf --ocr-language ara --preserve-formatting
cloakix batch scans protected --ocr-language hin --workers 1 --preserve-formatting
```

```python
from cloakix.documents.pdf import inspect_pdf

info = inspect_pdf("letter.pdf")
print(info.pages, info.metadata_fields, info.annotations, info.attachments, info.images)
```

The inventory describes top-level structures and page resources. It is
not a complete forensic analysis. The result is always a **new text-only
PDF**. No source object is copied. Decompressed page content is limited to
4 MiB per page and 32 MiB per file. Review the rendered pages.

Scans are refused by default. Use `--ocr` for English or `--ocr-language`
to select a pack. A file can mix scanned and digital pages. OCR reads only
the pages that need it, with a timeout of 45 seconds each. The output omits
the original image. OCR may misread a character and leave an identifier
undetected. Compare every page against its original and review the full
transcript before sharing.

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
- The CLI uses local rules unless you add `--ner` or `--multilingual-ner`.
  Set languages, regions and domains as needed. Run selectors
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
between records, before scans and before publication. The text of a
`DocumentError` is a fixed code such as `missing_selector`, `policy_blocked`
or `output_exists`. Its `message` says in plain words what to change. Neither
contains text from the file. Use a private destination directory. A temporary file in
that directory holds the processed contents until completion. Normal failures
remove it. Abrupt process termination may leave a temporary file. Publication
uses a non-overwriting rename on Windows and a hard link on POSIX.

## Reproduce the checks

```shell
python -m pytest -q tests/test_documents.py tests/test_document_batch.py tests/test_office.py tests/test_word.py tests/test_pdf.py tests/test_pdf_pages.py tests/test_form_labels.py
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
