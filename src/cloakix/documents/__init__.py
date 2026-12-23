"""Local document masking with bounded input and no overwrite."""

from __future__ import annotations

import csv
import os
import sys
from io import TextIOWrapper
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event
from typing import TextIO

from cloakix.gateway import Policy
from cloakix.masker import Masker

from ._core import DocumentError, FilePolicy, FileResult, Run
from .csv_io import write_csv
from .json_io import write_json
from .text import write_text

__all__ = ["DocumentError", "FilePolicy", "FileResult", "mask_file"]
_DEFAULT_FIELDS = FilePolicy()
_BINARY = {".xlsx", ".docx", ".pdf"}
FORMATS = {".txt", ".csv", ".json", ".jsonl"} | _BINARY
# The CLI shows this for the reasons install_office and install_pdf.
EXTRAS_HINT = 'Word, Excel and PDF files need extra packages. Run pip install "cloakix[office,pdf]"'


OCR_LANGUAGES = ("eng", "ara", "urd", "hin", "fra", "deu", "spa")


def _ocr_language(ocr: bool | str) -> str:
    if isinstance(ocr, bool):
        return "eng" if ocr else ""
    if isinstance(ocr, str) and ocr in OCR_LANGUAGES:
        return ocr
    raise DocumentError("invalid_ocr")


def _convert(data: bytes, kind: str, run: Run, ocr: str) -> bytes:
    if run.actions:
        raise DocumentError("selectors_not_supported")
    try:
        if len(data) > 16 * 1024 * 1024:
            raise DocumentError("document_limit")
        if kind == ".pdf":
            if sys.version_info < (3, 11):
                raise DocumentError("pdf_requires_python_311")
            from .pdf import convert_pdf

            return convert_pdf(data, run, ocr=ocr)
        from .office import convert_office

        return convert_office(data, run, kind)
    except DocumentError:
        raise
    except ImportError:
        raise DocumentError("install_pdf" if kind == ".pdf" else "install_office") from None
    except OSError:
        raise DocumentError("file_io") from None
    except Exception:
        raise DocumentError("invalid_document") from None


def _write_text(reader: TextIO, text: TextIO, kind: str, run: Run) -> None:
    if reader.read(1) == "\ufeff":
        text.write("\ufeff")
    else:
        reader.seek(0)
    if kind == ".txt":
        write_text(reader, text, run)
    elif kind == ".csv":
        write_csv(reader, text, run)
    else:
        write_json(reader, text, run, lines=kind == ".jsonl")


def mask_file(
    source: str | Path,
    destination: str | Path,
    *,
    fields: FilePolicy = _DEFAULT_FIELDS,
    policy: Policy | None = None,
    cancel: Event | None = None,
    ocr: bool | str = False,
    preserve_formatting: bool = False,
) -> FileResult:
    """Mask a supported document into a new file of the same format.

    The default detector uses local English and Arabic rules. Pass a gateway
    policy for other profiles. On POSIX the output directory must support hard links.
    """
    src, dst = Path(source), Path(destination)
    kind = src.suffix.lower()
    if kind not in FORMATS or dst.suffix.lower() != kind:
        raise DocumentError("unsupported_format")
    language = _ocr_language(ocr)
    if language and kind != ".pdf":
        raise DocumentError("invalid_ocr")
    if not isinstance(fields, FilePolicy):
        raise DocumentError("invalid_policy")
    run = Run(fields, policy if policy is not None else Policy(Masker(ner=False)), cancel)
    run.preserve_formatting = preserve_formatting
    run.check()
    temp = None
    try:
        if not src.is_file():
            raise DocumentError("invalid_source")
        if dst.exists() or dst.is_symlink():
            raise DocumentError("output_exists")
        with NamedTemporaryFile(delete=False, prefix=".cloakix-", dir=dst.parent) as writer:
            temp = Path(writer.name)
            if kind in _BINARY:
                with src.open("rb") as stream:
                    writer.write(_convert(stream.read(16 * 1024 * 1024 + 1), kind, run, language))
            else:
                with src.open("r", encoding="utf-8", newline="") as reader:
                    text = TextIOWrapper(writer.file, encoding="utf-8", newline="")
                    try:
                        _write_text(reader, text, kind, run)
                    finally:
                        text.detach()
            writer.flush()
            os.fsync(writer.fileno())
        run.check()
        # Publish only a complete file. A competing writer cannot be overwritten.
        if os.name == "nt":
            # Windows rename fails if the destination already exists.
            os.rename(temp, dst)
            temp = None
        else:
            os.link(temp, dst)
        return run.result
    except DocumentError:
        raise
    except FileExistsError:
        raise DocumentError("output_exists") from None
    except (ValueError, csv.Error, RecursionError):
        raise DocumentError("invalid_document") from None
    except OSError:
        raise DocumentError("file_io") from None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
