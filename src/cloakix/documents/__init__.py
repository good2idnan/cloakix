"""Local document masking with bounded input and no overwrite."""

from __future__ import annotations

import csv
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event

from cloakix.gateway import Policy
from cloakix.masker import Masker

from ._core import DocumentError, FilePolicy, FileResult, Run
from .csv_io import write_csv
from .json_io import write_json
from .text import write_text

__all__ = ["DocumentError", "FilePolicy", "FileResult", "mask_file"]
_DEFAULT_FIELDS = FilePolicy()


def mask_file(
    source: str | Path,
    destination: str | Path,
    *,
    fields: FilePolicy = _DEFAULT_FIELDS,
    policy: Policy | None = None,
    cancel: Event | None = None,
) -> FileResult:
    """Mask a UTF-8 TXT, CSV, JSON or JSONL file into a new file of the same format.

    The default detector uses local English and Arabic rules. Pass a gateway
    policy for other profiles. On POSIX the output directory must support hard links.
    """
    src, dst = Path(source), Path(destination)
    kind = src.suffix.lower()
    if kind not in {".txt", ".csv", ".json", ".jsonl"} or dst.suffix.lower() != kind:
        raise DocumentError("unsupported_format")
    if not isinstance(fields, FilePolicy):
        raise DocumentError("invalid_policy")
    run = Run(fields, policy if policy is not None else Policy(Masker(ner=False)), cancel)
    run.check()
    temp = None
    try:
        if not src.is_file():
            raise DocumentError("invalid_source")
        if dst.exists() or dst.is_symlink():
            raise DocumentError("output_exists")
        with (
            src.open("r", encoding="utf-8", newline="") as reader,
            NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="",
                delete=False,
                prefix=".cloakix-",
                dir=dst.parent,
            ) as writer,
        ):
            temp = Path(writer.name)
            if reader.read(1) == "\ufeff":
                writer.write("\ufeff")
            else:
                reader.seek(0)
            if kind == ".txt":
                write_text(reader, writer.file, run)
            elif kind == ".csv":
                write_csv(reader, writer.file, run)
            else:
                write_json(reader, writer.file, run, lines=kind == ".jsonl")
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
