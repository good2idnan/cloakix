"""Synthetic file fixtures only. Read back the actual output on disk."""

import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from cloakix import Masker
from cloakix.cli import main
from cloakix.documents import DocumentError, FilePolicy, mask_file
from cloakix.gateway import Policy, Rule

MAIL = "jose@example.org"
HIDDEN = "[REDACTED]"


@pytest.mark.parametrize(
    "kind,content",
    [
        ("csv", '"title",body\n"open","contact jose@example.org"\r\n"multi\nline","""ok"""'),
        ("json", '{\r\n    "key" : [ "jose@example.org", 1.00, {"a": "ok"} ]\r\n}\n'),
        ("jsonl", '  {"mail":"jose@example.org"}\r\n{"name":"ok"}'),
    ],
)
def test_keep_record_formatting(tmp_path, kind, content):
    src, dst = paths(tmp_path, kind, content)
    mask_file(src, dst, preserve_formatting=True)
    assert dst.read_bytes().decode() == content.replace(MAIL, HIDDEN)


def paths(folder, extension, content):
    src, dst = (folder / f"{name}.{extension}" for name in ("source", "masked"))
    src.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return src, dst


def test_text_bom_line_endings_empty_lines_and_multilingual_rules(tmp_path):
    original = "\ufeffContact josé@example.org\r\n\nمیرا نام علی ہے۔\rMera naam Fatima Noor hai."
    src, dst = paths(tmp_path, "txt", original)
    policy = Policy(Masker(ner=False, languages=["en", "ur"]))
    result = mask_file(src, dst, policy=policy)
    assert src.read_bytes().decode() == original
    assert dst.read_bytes().decode() == (
        "\ufeffContact [REDACTED]\r\n\nمیرا نام [REDACTED] ہے۔\rMera naam [REDACTED] hai."
    )
    assert result.records == 4 and result.replacements == 3


def test_streaming_links_span_records_but_not_files(tmp_path):
    lines = [MAIL, *(f"user{i}@example.org" for i in range(500)), MAIL]
    src, dst = paths(tmp_path, "txt", "\n".join(lines))
    fields = FilePolicy(link=True)
    mask_file(src, dst, fields=fields)
    result = dst.read_text("utf-8").splitlines()
    assert result[0] == result[-1] and len(set(result)) == 501
    assert all(re.fullmatch(r"<PII_[0-9a-f]{32}>", tag) for tag in result)
    other = tmp_path / "second.txt"
    mask_file(src, other, fields=fields)
    assert other.read_text("utf-8").splitlines()[0] != result[0]


def test_csv_quoted_multiline_and_sensitive_fields_take_priority(tmp_path):
    original = (
        "\ufeffid,notes,private,unchanged\r\n"
        '007,"First line,\r\n""email"" jose@example.org",password: secret,keep@example.org\r\n'
        "008,مرحبا,unrecognized,0012\r\n"
    )
    src, dst = paths(tmp_path, "csv", original)
    result = mask_file(src, dst, fields=FilePolicy(scan=("notes",), redact=("private",)))
    assert dst.read_bytes().startswith(b"\xef\xbb\xbf")
    with dst.open(encoding="utf-8-sig", newline="") as stream:
        assert list(csv.reader(stream)) == [
            ["id", "notes", "private", "unchanged"],
            ["007", 'First line,\r\n"email" [REDACTED]', HIDDEN, "keep@example.org"],
            ["008", "مرحبا", HIDDEN, "0012"],
        ]
    assert (result.records, result.scanned_fields, result.redacted_fields) == (2, 2, 2)
    assert result.replacements == 3


def test_csv_default_scans_every_column_and_preserves_empty_cells(tmp_path):
    src, dst = paths(tmp_path, "csv", f"a,b,c\n{MAIL},,{MAIL}\n\n")
    result = mask_file(src, dst)
    assert dst.read_text("utf-8") == f"a,b,c\n{HIDDEN},,{HIDDEN}\n\n"
    assert result.replacements == 2


def test_json_pointers_arrays_escapes_and_numeric_fields(tmp_path):
    data = {
        "patients": [
            {"meta": {"a/b~c": 711}, "notes": [MAIL, "ok"], "keep": "keep@example.org"},
            {"meta": {"a/b~c": 712}, "notes": [None, "hi " + MAIL], "keep": False},
        ],
        "price": 2.25,
        "secret": {"raw": "password: secret"},
        "other": [1, None, "ب", True],
    }
    src, dst = paths(tmp_path, "json", json.dumps(data))
    result = mask_file(
        src,
        dst,
        fields=FilePolicy(
            scan=("/patients/*/notes/*",), redact=("/patients/*/meta/a~1b~0c", "/secret")
        ),
    )
    for patient in data["patients"]:
        patient["meta"]["a/b~c"] = None
    data["patients"][0]["notes"][0] = HIDDEN
    data["patients"][1]["notes"][1] = "hi " + HIDDEN
    data["secret"] = None
    assert json.loads(dst.read_text("utf-8")) == data
    assert result.records == 1 and result.replacements == 5


def test_jsonlines_linked_values_and_index_selection(tmp_path):
    src, dst = paths(tmp_path, "jsonl", (json.dumps([MAIL, MAIL]) + "\n") * 3)
    result = mask_file(src, dst, fields=FilePolicy(scan=("/1",), link=True))
    rows = [json.loads(line) for line in dst.read_text("utf-8").splitlines()]
    assert result.records == len(rows) == 3
    assert all(row[0] == MAIL and row[1] == rows[0][1] != MAIL for row in rows)


def test_json_default_preserves_keys_and_nontext_types(tmp_path):
    src, dst = paths(tmp_path, "json", json.dumps({MAIL: [MAIL, 0, True, None]}))
    mask_file(src, dst)
    assert json.loads(dst.read_text("utf-8")) == {MAIL: [HIDDEN, 0, True, None]}


@pytest.mark.parametrize(
    "extension,content,reason",
    [
        ("csv", "a,a\nx,y", "invalid_header"),
        ("csv", ",b\nx,y", "invalid_header"),
        ("csv", "x,y\n1,2\n3", "invalid_row"),
        ("csv", 'x,y\n1,2\n3,"unfinished', "invalid_document"),
        ("csv", 'a,b\n"' + ("a\n" * 33000) + '",ok', "record_limit"),
        ("txt", "prefix\n" + ("a" * 65537), "record_limit"),
        ("txt", b"ok\n\xff", "invalid_document"),
        ("txt", "ok\nvalue\x00", "invalid_text"),
        ("json", '{"a":1,"a":2}', "invalid_document"),
        ("json", '{"a":NaN}', "invalid_document"),
        ("json", "[1e999]", "number_precision"),
        ("json", "[" * 66 + "]" * 66, "depth_limit"),
        ("jsonl", '{"a":1}\nnot json\n', "invalid_document"),
        ("rtf", "placeholder", "unsupported_format"),
    ],
    ids=[
        "duplicate-header",
        "empty-header",
        "ragged-row",
        "open-quote",
        "long-csv",
        "long-txt",
        "invalid-utf8",
        "nul",
        "duplicate-key",
        "nan",
        "overflow",
        "depth",
        "broken-jsonl",
        "unsupported",
    ],
)
def test_errors_publish_nothing(tmp_path, extension, content, reason):
    src, dst = paths(tmp_path, extension, content)
    initial = src.read_bytes()
    with pytest.raises(DocumentError, match=reason):
        mask_file(src, dst)
    assert src.read_bytes() == initial and not dst.exists()
    assert not list(tmp_path.glob(".cloakix-*"))


@pytest.mark.parametrize(
    "extension,content,fields,reason",
    [
        ("txt", MAIL, ("notes",), "selectors_not_supported"),
        ("csv", "a,b\nx,y", ("q",), "missing_selector"),
        ("json", '{"a":1}', ("a",), "invalid_json_pointer"),
        ("json", '{"a":1}', ("/c",), "missing_selector"),
        ("json", '{"a":1}', ("/a",), "scan_requires_text"),
        ("json", '["value"]', ("/*", "/0"), "ambiguous_selector"),
    ],
)
def test_invalid_selection_never_publishes(tmp_path, extension, content, fields, reason):
    src, dst = paths(tmp_path, extension, content)
    with pytest.raises(DocumentError, match=reason):
        mask_file(src, dst, fields=FilePolicy(scan=fields))
    assert not dst.exists()


def test_existing_file_and_competing_publishers(tmp_path):
    src, dst = paths(tmp_path, "txt", MAIL)
    with pytest.raises(DocumentError, match="output_exists"):
        mask_file(src, src)

    def process(_):
        try:
            mask_file(src, dst)
            return "published"
        except DocumentError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=3) as pool:
        outcomes = list(pool.map(process, range(3)))
    assert sorted(outcomes) == ["output_exists", "output_exists", "published"]
    assert dst.read_text("utf-8") == HIDDEN and src.read_text("utf-8") == MAIL
    assert not list(tmp_path.glob(".cloakix-*"))


def test_policy_and_cancellation_are_fail_closed(tmp_path, monkeypatch):
    src, dst = paths(tmp_path, "txt", f"hello\n{MAIL}")
    strict = Policy(Masker(ner=False), inbound={"EMAIL": Rule("block")})
    with pytest.raises(DocumentError, match="policy_blocked"):
        mask_file(src, dst, policy=strict)
    cancel = Event()

    def interrupt(text, direction):
        cancel.set()
        return []

    monkeypatch.setattr(strict, "decisions", interrupt)
    with pytest.raises(DocumentError, match="cancelled"):
        mask_file(src, dst, policy=strict, cancel=cancel)
    assert not dst.exists() and not list(tmp_path.glob(".cloakix-*"))


def test_cli_outputs_counts_and_no_source_content(tmp_path, capsys):
    src, dst = paths(tmp_path, "csv", f"account,note\ninternal,{MAIL}\n")
    args = ["file", str(src), str(dst), "--scan", "note", "--redact", "account"]
    assert main(args) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["replacements"] == 2 and MAIL not in captured.out
    assert dst.read_text("utf-8") == f"account,note\n{HIDDEN},{HIDDEN}\n"
    assert main(args) == 1
    error = capsys.readouterr().err
    assert "output_exists" in error and str(src) not in error and MAIL not in error


def test_limits_on_document_and_values(tmp_path, monkeypatch):
    from cloakix.documents import json_io

    src, dst = paths(tmp_path, "json", json.dumps("x" * 65537))
    with pytest.raises(DocumentError, match="record_limit"):
        mask_file(src, dst)
    monkeypatch.setattr(json_io, "MAX_JSON", 100)
    with pytest.raises(DocumentError, match="document_limit"):
        mask_file(src, dst)
    assert not dst.exists()


def test_detector_failure_cannot_publish_or_disclose_input(tmp_path, monkeypatch):
    detector = Policy(Masker(ner=False))
    src, dst = paths(tmp_path, "txt", "hello\n" + MAIL)

    def broken(text, direction):
        if text == MAIL:
            raise RuntimeError(text)
        return []

    monkeypatch.setattr(detector, "decisions", broken)
    with pytest.raises(DocumentError, match=r"^scan_failed$"):
        mask_file(src, dst, policy=detector)
    assert not dst.exists() and not list(tmp_path.glob(".cloakix-*"))


def test_field_policy_and_explicit_block_priority(tmp_path):
    for options in [
        {"scan": ("a",), "redact": ("a",)},
        {"scan": "column"},
        {"link": "false"},
    ]:
        with pytest.raises(DocumentError):
            FilePolicy(**options)
    src, dst = paths(tmp_path, "csv", f"account,private\n{MAIL},password=test\n")
    # Explicit redaction removes the whole password field without running a detector.
    rules = Policy(Masker(ner=False), inbound={"EMAIL": Rule("redact")})
    fields = FilePolicy(scan=("account",), redact=("private",), link=True)
    mask_file(src, dst, policy=rules, fields=fields)
    assert dst.read_text("utf-8") == f"account,private\n{HIDDEN},{HIDDEN}\n"


def test_cli_nested_paths_and_rules_only(tmp_path, capsys):
    src, dst = paths(
        tmp_path, "json", json.dumps([{"secret": 123, "notes": "Mera naam Hina Khan hai."}])
    )
    assert (
        main(
            [
                "file",
                str(src),
                str(dst),
                "--languages",
                "en,ur",
                "--scan",
                "/*/notes",
                "--redact",
                "/*/secret",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["replacements"] == 2
    assert json.loads(dst.read_text("utf-8")) == [
        {"secret": None, "notes": "Mera naam [REDACTED] hai."}
    ]
