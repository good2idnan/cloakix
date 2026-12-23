"""Shared file policies and per-file state. No per-value registry is retained."""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from threading import Event
from typing import Literal

from cloakix.gateway import Policy
from cloakix.gateway.policy import Decision
from cloakix.recognizers.names import is_name_label

MAX_RECORD = 65_536
MAX_JSON = 4_194_304
REDACTED = "[REDACTED]"
Action = Literal["scan", "redact", "keep"]
Edit = tuple[int, int, str]
# The command line and the playground show these when a file is refused.
EXTRAS_HINT = 'Word, Excel and PDF files need extra packages. Run pip install "cloakix[office,pdf]"'
REASONS = {
    "ambiguous_selector": "A field is selected twice.",
    "ambiguous_text": "The text in this PDF cannot be read reliably.",
    "busy": "Another file is being processed. Try again in a moment.",
    "cancelled": "Cancelled.",
    "cell_limit": "A cell is longer than Excel allows.",
    "depth_limit": "The JSON is nested more than 64 levels deep.",
    "document_limit": "The file is too large or too complex.",
    "empty_file": "The file is empty.",
    "file_io": "The file could not be read or saved. Text files must use UTF-8.",
    "font_required": "This computer has no font for some of the letters.",
    "image_requires_ocr": "A page is a scan or mostly a picture. Choose an OCR language for it.",
    "install_office": EXTRAS_HINT,
    "install_pdf": EXTRAS_HINT,
    "invalid_archive": "This Word or Excel file is damaged or packed in an unusual way.",
    "invalid_directory": "Choose an existing folder and an output folder outside it.",
    "invalid_document": "The file is damaged, old or locked, or its type does not match its name.",
    "invalid_header": "The first CSV row needs a different, nonempty name for each column.",
    "invalid_json_pointer": "A JSON field must look like /patients/0/name.",
    "invalid_ocr": "OCR needs a PDF file and a supported language.",
    "invalid_policy": "The field settings are not valid.",
    "invalid_retries": "Use 0 to 3 retries.",
    "invalid_row": "A CSV row has more or fewer columns than the first row.",
    "invalid_selector": "A selected field name is not valid.",
    "invalid_source": "The file was not found.",
    "invalid_text": "The file is not plain text.",
    "invalid_workers": "Use 1 to 8 workers.",
    "missing_selector": "A selected field is not in the file.",
    "model_unavailable": "The AI model is not available.",
    "number_precision": "A JSON number has too many digits to copy exactly.",
    "ocr_failed": "The scan could not be read.",
    "ocr_pack_missing": "The Tesseract pack for this language is not installed.",
    "output_exists": "The output file already exists. Choose a new name.",
    "output_mismatch": "The masked copy failed its final check, so it was not saved.",
    "page_limit": "The PDF has more than 50 pages. Split it first.",
    "pdf_requires_python_311": "PDF files need Python 3.11 or newer.",
    "policy_blocked": "It contains a password, key or another blocked value.",
    "record_limit": "One line, record or page has more than 65,536 characters.",
    "scan_failed": "Detection failed, so nothing was saved.",
    "scan_requires_text": "A field to scan is not text.",
    "selectors_not_supported": "Fields can be selected only in CSV and JSON files.",
    "tesseract_required": "Tesseract OCR is not installed.",
    "unsupported_format": "This file type is not supported, or the two file types differ.",
    "unsupported_layout": "The layout is not supported, such as sideways text in a PDF.",
    "unsupported_object": "It has content that cannot be checked, such as forms or attachments.",
    "unsupported_pdf": "The PDF is protected. Save an unlocked copy first.",
    "unsupported_text": "The PDF has no text.",
}


class DocumentError(ValueError):
    """A fixed reason code and a plain explanation. Never include source values.

    ``str(error)`` is the code, which stays stable. ``error.message`` says what to change.
    """

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(code)
        self.message = message or REASONS.get(code, "The file cannot be processed.")


def splice(parts: Iterable[str], edits: Iterable[Edit]) -> Iterator[str]:
    """Apply edits to one text that is stored in parts, such as runs of different styles.

    A value can span several parts. Its replacement goes into the first one.
    """
    pending = iter(edits)
    edit = next(pending, None)
    offset = cursor = 0
    for text in parts:
        end = offset + len(text)
        chunk = ""
        while edit and edit[0] < end:
            chunk += text[cursor - offset : edit[0] - offset] + edit[2]
            cursor = edit[1]
            edit = next(pending, None)
        if cursor < end:
            chunk += text[cursor - offset :]
            cursor = end
        yield chunk
        offset = end


@dataclass(frozen=True, repr=False)
class FilePolicy:
    """With no selectors, scan all string values. Otherwise edit only named fields."""

    scan: tuple[str, ...] = ()
    redact: tuple[str, ...] = ()
    link: bool = False

    def __post_init__(self) -> None:
        if type(self.link) is not bool:
            raise DocumentError("invalid_policy")
        for names in (self.scan, self.redact):
            if not isinstance(names, tuple) or any(
                not isinstance(n, str) or not n or len(n) > 1024 for n in names
            ):
                raise DocumentError("invalid_selector")
        all_names = self.scan + self.redact
        if len(all_names) != len(set(all_names)) or len(all_names) > 256:
            raise DocumentError("invalid_selector")


@dataclass
class FileResult:
    """Aggregate counts only. A JSON document counts as one record."""

    records: int = 0
    scanned_fields: int = 0
    redacted_fields: int = 0
    replacements: int = 0


class Run:
    def __init__(self, fields: FilePolicy, policy: Policy, cancel: Event | None) -> None:
        self.policy = policy
        self.actions: dict[str, Action] = dict.fromkeys(fields.scan, "scan")
        self.actions.update(dict.fromkeys(fields.redact, "redact"))
        self.key = secrets.token_bytes(32) if fields.link else None
        self.cancel = cancel
        self.result = FileResult()
        self.preview: Callable[[str, str], None] | None = None
        self.preserve_formatting = False
        self.edits: list[Edit] = []
        # Formats that repeat values (Excel shared strings) set this to scan each value once.
        self.memo: dict[str, tuple[str, int, tuple[Edit, ...]]] | None = None

    def check(self) -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise DocumentError("cancelled")

    def apply(
        self,
        text: str,
        action: Action = "scan",
        more: Callable[[str], list[Decision]] | None = None,
    ) -> str:
        """Mask one value. ``more`` can add findings that need text from another place."""
        self.edits.clear()
        memo = self.memo if action == "scan" and text else None
        cached = memo.get(text) if memo is not None else None
        if cached is not None:
            self.check()
            result, replacements, edits = cached
            self.result.scanned_fields += 1
            self.result.replacements += replacements
            self.edits.extend(edits)
        else:
            before = self.result.replacements
            result = self._replace(text, action, more)
            if memo is not None:
                memo[text] = (result, self.result.replacements - before, tuple(self.edits))
        if self.preview and text:
            self.preview(text, result)
        return result

    def replacement(self, kind: str, value: str) -> str | None:
        if self.key:
            digest = hmac.digest(self.key, value.encode(), "sha256").hex()[:32]
            return f"<PII_{digest}>"
        return REDACTED

    def _replace(
        self, text: str, action: Action, more: Callable[[str], list[Decision]] | None = None
    ) -> str:
        if action == "keep" or not text:
            return text
        self.check()
        if action == "redact":
            self.result.redacted_fields += 1
            self.result.replacements += 1
            return REDACTED

        decisions = self.decide(text)
        if is_name_label(text):  # "Patient name" itself is not a name
            decisions = [d for d in decisions if d.primary != "PERSON"]
        if more is not None:
            found, decisions = [*decisions, *more(text)], []
            for d in sorted(found, key=lambda d: d.start):
                if decisions and d.start < decisions[-1].end:
                    decisions[-1] = replace(decisions[-1], end=max(d.end, decisions[-1].end))
                else:
                    decisions.append(d)
        self.result.scanned_fields += 1
        return self.rewrite(text, decisions)

    def decide(self, text: str) -> list[Decision]:
        """Find the values in one piece of text. A blocked value stops the whole file."""
        self.check()
        if len(text) > MAX_RECORD:
            raise DocumentError("record_limit")
        try:
            decisions = self.policy.decisions(text, "input")
        except Exception:
            raise DocumentError("scan_failed") from None
        if any(d.action == "block" for d in decisions):
            raise DocumentError("policy_blocked")
        return decisions

    def label(self, decision: Decision, value: str) -> str | None:
        """Choose and count the replacement for one value. None leaves it visible."""
        text = self.replacement(decision.primary, value) if decision.action == "mask" else REDACTED
        if text is not None:
            self.result.replacements += 1
        return text

    def rewrite(self, text: str, decisions: Iterable[Decision]) -> str:
        """Replace values in one piece of text and remember where."""
        self.edits.clear()
        for d in decisions:
            label = self.label(d, text[d.start : d.end])
            if label is not None:
                self.edits.append((d.start, d.end, label))
        return next(splice([text], self.edits))
