# Mask local files

The Phase 4 pilot adds `cloakix file` and `cloakix.documents.mask_file`.
Run `python -m pip install -e .` from a checkout that includes this feature.
The default profile uses local English and Arabic rules, GCC and Egypt
formats and healthcare labels. No API server or LLM is required.

Use UTF-8 input and a **new destination** with the same extension. Start with
a synthetic copy and inspect the output before sharing it. The CLI prints
counts on success and returns a nonzero exit code on failure.

## Choose the fields

```shell
cloakix file notes.txt masked.txt --languages ar,en,ur,hi --regions gcc,eg,pk
cloakix file visits.csv masked.csv --redact account --scan notes
cloakix file cases.json masked.json --redact "/patients/*/id" --scan "/patients/*/notes"
cloakix file events.jsonl masked.jsonl --scan "/text" --link
```

**With no selectors**, the default is to scan all text values. CSV headers,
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
python -m pytest -q tests/test_documents.py
python -m benchmarks.document_memory
```

The [CSV benchmark](../benchmarks/document_memory.py) writes synthetic rows
with a 4,096-character unselected field, a fully redacted ID and a distinct
email in scanned text. It checks all output rows, ordering and field values.
The Windows Python 3.12 run measured the following incremental Python
allocations with `tracemalloc` after detector warmup.

| Rows | Input bytes | Peak traced bytes |
|---:|---:|---:|
| 512 | 2,115,276 | 243,823 |
| 8,192 | 33,870,612 | 221,758 |

The test allows up to 2 MiB of peak growth. These measurements exclude process
startup and native model memory. They describe this workload only.
