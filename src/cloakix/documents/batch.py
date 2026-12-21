"""Bounded, non-recursive masking with per-file atomic publication."""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event

from cloakix.gateway import Policy

from . import FORMATS, DocumentError, FilePolicy, FileResult, _ocr_language, mask_file


@dataclass
class BatchResult:
    completed: int = 0
    records: int = 0
    replacements: int = 0
    retries: int = 0
    skipped: int = 0
    cancelled: bool = False
    failures: dict[str, int] = field(default_factory=dict)


def mask_directory(
    source: str | Path,
    destination: str | Path,
    *,
    workers: int = 2,
    retries: int = 1,
    fields: FilePolicy | None = None,
    policy_factory: Callable[[], Policy] | None = None,
    cancel: Event | None = None,
    ocr: bool | str = False,
    preserve_formatting: bool = False,
) -> BatchResult:
    """Process regular files, with at most one outstanding job per worker."""
    if type(workers) is not int or not 1 <= workers <= 8:
        raise DocumentError("invalid_workers")
    if type(retries) is not int or not 0 <= retries <= 3:
        raise DocumentError("invalid_retries")
    _ocr_language(ocr)
    src, dst = Path(source).resolve(), Path(destination).resolve()
    if not src.is_dir() or src == dst or dst.is_relative_to(src):
        raise DocumentError("invalid_directory")
    event = cancel or Event()
    result = BatchResult()
    selection = fields if fields is not None else FilePolicy()
    dst.mkdir(exist_ok=True)

    def process(path: Path) -> tuple[FileResult | None, str, int]:
        attempt = 0
        while not event.is_set():
            try:
                report = mask_file(
                    path,
                    dst / path.name,
                    fields=selection,
                    cancel=event,
                    policy=policy_factory() if policy_factory else None,
                    ocr=ocr if path.suffix.lower() == ".pdf" else False,
                    preserve_formatting=preserve_formatting,
                )
                return report, "", attempt
            except DocumentError as error:
                if str(error) != "file_io" or attempt >= retries:
                    return None, str(error), attempt
                attempt += 1
                event.wait(0.1 * 2 ** (attempt - 1))
        return None, "cancelled", attempt

    pending: set[Future[tuple[FileResult | None, str, int]]] = set()
    with os.scandir(src) as entries, ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            exhausted = False
            while pending or (not exhausted and not event.is_set()):
                while len(pending) < workers and not exhausted and not event.is_set():
                    entry = next(entries, None)
                    if entry is None:
                        exhausted = True
                    elif (
                        not entry.is_file(follow_symlinks=False)
                        or Path(entry.name).suffix.lower() not in FORMATS
                    ):
                        result.skipped += 1
                    else:
                        pending.add(pool.submit(process, Path(entry.path)))
                if not pending:
                    break
                finished, pending = wait(pending, return_when=FIRST_COMPLETED)
                for future in finished:
                    report, reason, attempts = future.result()
                    result.retries += attempts
                    if report is None:
                        result.failures[reason] = result.failures.get(reason, 0) + 1
                    else:
                        result.completed += 1
                        result.records += report.records
                        result.replacements += report.replacements
        except BaseException:
            event.set()
            raise
    result.cancelled = event.is_set()
    return result
