"""Command line interface.

Commands include ``cloakix mask``, ``cloakix file``, ``cloakix serve`` and ``cloakix entities``.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import sys
from collections.abc import Sequence

from cloakix import __version__
from cloakix.entities import ENTITIES
from cloakix.operators import OPERATORS


def _utf8_stdout() -> None:
    # Windows consoles default to a legacy code page that cannot print Arabic.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def _document_languages(args: argparse.Namespace) -> list[str]:
    languages = _split(args.languages)
    code = {
        "eng": "en",
        "ara": "ar",
        "hin": "hi",
        "urd": "ur",
        "fra": "fr",
        "deu": "de",
        "spa": "es",
    }.get(args.ocr_language)
    if code and code not in languages:
        languages.append(code)
    return languages


def _cmd_mask(args: argparse.Namespace) -> int:
    from cloakix.masker import Masker

    text = args.text if args.text is not None else sys.stdin.read()
    masker = Masker(
        languages=_split(args.languages),
        regions=_split(args.regions),
        domains=_split(args.domains),
        ner=False if args.no_ner else None,
        multilingual_ner=args.multilingual_ner,
        operator=args.operator,
    )
    result = masker.mask(text, language_hint=args.language_hint)
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(result.text)
    return 0


def _cmd_file(args: argparse.Namespace) -> int:
    from dataclasses import asdict

    from cloakix.documents import EXTRAS_HINT, DocumentError, FilePolicy, mask_file
    from cloakix.gateway import Policy
    from cloakix.masker import Masker

    try:
        fields = FilePolicy(scan=tuple(args.scan), redact=tuple(args.redact), link=args.link)
        detector = Masker(
            languages=_document_languages(args),
            regions=_split(args.regions),
            domains=_split(args.domains),
            ner=args.ner or args.multilingual_ner,
            multilingual_ner=args.multilingual_ner,
        )
        result = mask_file(
            args.source,
            args.destination,
            fields=fields,
            policy=Policy(detector),
            ocr=args.ocr_language or args.ocr,
            preserve_formatting=args.preserve_formatting,
        )
    except DocumentError as exc:
        missing = str(exc) in ("install_office", "install_pdf")
        print(EXTRAS_HINT if missing else f"File masking failed ({exc})", file=sys.stderr)
        return 1
    except ImportError:
        from cloakix.ner.transformers_ner import INSTALL_HINT

        print(INSTALL_HINT, file=sys.stderr)
        return 1
    except ValueError:
        print("Invalid detector configuration", file=sys.stderr)
        return 1
    print(json.dumps(asdict(result)))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    from dataclasses import asdict

    from cloakix.documents import EXTRAS_HINT, DocumentError, FilePolicy
    from cloakix.documents.batch import mask_directory
    from cloakix.gateway import Policy
    from cloakix.masker import Masker

    try:
        fields = FilePolicy(scan=tuple(args.scan), redact=tuple(args.redact), link=args.link)

        def factory() -> Policy:
            return Policy(
                Masker(
                    languages=_document_languages(args),
                    regions=_split(args.regions),
                    domains=_split(args.domains),
                    ner=args.ner or args.multilingual_ner,
                    multilingual_ner=args.multilingual_ner,
                )
            )

        # Load any models once before the workers start. Keeping this policy alive also
        # keeps the shared model pipeline cached for every worker.
        warm = factory()
        warm.masker.load()
        result = mask_directory(
            args.source,
            args.destination,
            fields=fields,
            policy_factory=factory,
            workers=args.workers,
            retries=args.retries,
            ocr=args.ocr_language or args.ocr,
            preserve_formatting=args.preserve_formatting,
        )
    except ImportError:
        from cloakix.ner.transformers_ner import INSTALL_HINT

        print(INSTALL_HINT, file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        reason = str(exc) if isinstance(exc, DocumentError) else "invalid_configuration"
        print(f"Batch stopped ({reason})", file=sys.stderr)
        return 1
    print(json.dumps(asdict(result), sort_keys=True))
    if result.failures.keys() & {"install_office", "install_pdf"}:
        print(EXTRAS_HINT, file=sys.stderr)
    return int(bool(result.failures or result.cancelled))


def _cmd_playground(args: argparse.Namespace) -> int:
    # The dedicated loopback process only opens snapshots prepared by download-models.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    try:
        import uvicorn

        from cloakix.playground import create_app
    except ImportError:
        print('Install the API extra with pip install "cloakix[api]"', file=sys.stderr)
        return 1
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, access_log=False)
    return 0


def _loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def _cmd_serve(args: argparse.Namespace) -> int:
    if not os.environ.get("CLOAKIX_API_KEY") and not _loopback(args.host) and not args.allow_no_key:
        print(
            f"Refusing to serve on {args.host} without CLOAKIX_API_KEY. Set a key, or pass "
            "--allow-no-key only if a trusted proxy authenticates every request.",
            file=sys.stderr,
        )
        return 2
    try:
        import uvicorn
    except ImportError:
        print('The API needs extra packages: pip install "cloakix[api]"', file=sys.stderr)
        return 1
    uvicorn.run("cloakix.api.app:app", host=args.host, port=args.port, workers=args.workers)
    return 0


def _cmd_download(args: argparse.Namespace) -> int:
    from cloakix.masker import Masker
    from cloakix.ner.transformers_ner import INSTALL_HINT

    try:
        masker = Masker(
            languages=_split(args.languages), ner=True, multilingual_ner=args.multilingual_ner
        )
        if not masker.ner_enabled:
            print("Rules only. Use --multilingual-ner to cache the shared model.")
            return 0
        masker.load()
    except ImportError:
        print(INSTALL_HINT, file=sys.stderr)
        return 1
    print("Models are cached. Set HF_HUB_OFFLINE=1 to run without internet.")
    return 0


def _cmd_entities(_: argparse.Namespace) -> int:
    for e in ENTITIES.values():
        default = "masked" if e.masked_by_default else "kept"
        print(f"{e.name:<18} {default:<7} {e.description}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cloakix", description="Detect and mask personal identifiers in multilingual text."
    )
    parser.add_argument("--version", action="version", version=f"cloakix {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("mask", help="mask text given as argument or on stdin")
    p.add_argument("text", nargs="?", help="text to mask (reads stdin when omitted)")
    p.add_argument("--languages", default="ar,en")
    p.add_argument("--regions", default="gcc,eg")
    p.add_argument("--language-hint", help="enabled language for ambiguous script runs")
    p.add_argument("--domains", default="healthcare")
    p.add_argument("--operator", default="tag", choices=[o for o in OPERATORS if o != "hash"])
    models = p.add_mutually_exclusive_group()
    models.add_argument("--no-ner", action="store_true", help="rules only, no NER models")
    models.add_argument(
        "--multilingual-ner", action="store_true", help="use shared multilingual NER"
    )
    p.add_argument("--json", action="store_true", help="print masked text and entities as JSON")
    p.set_defaults(func=_cmd_mask)

    from cloakix.documents import OCR_LANGUAGES

    rules_note = (
        "Rules only by default: names are found after titles such as Dr. or الدكتور. "
        "Add --ner to also find other names."
    )
    p = sub.add_parser(
        "file", help="mask a text, data, Office or PDF file locally", description=rules_note
    )
    p.add_argument("--ocr-language", choices=OCR_LANGUAGES, help="enable OCR with this pack")
    p.add_argument("--preserve-formatting", action="store_true")
    p.add_argument(
        "--ocr", action="store_true", help="allow offline English OCR for scanned PDF pages"
    )
    p.add_argument("source")
    p.add_argument("destination", help="new output file with the same extension")
    p.add_argument("--scan", action="append", default=[], help="scan a CSV column or JSON pointer")
    p.add_argument("--redact", action="append", default=[], help="remove a field in full")
    p.add_argument("--link", action="store_true", help="link exact matches inside this file")
    p.add_argument("--languages", default="ar,en")
    p.add_argument("--regions", default="gcc,eg")
    p.add_argument("--domains", default="healthcare")
    models = p.add_mutually_exclusive_group()
    models.add_argument("--ner", action="store_true", help="enable configured NER models")
    models.add_argument("--multilingual-ner", action="store_true", help="use shared NER")
    p.set_defaults(func=_cmd_file)

    p = sub.add_parser(
        "batch",
        help="mask a directory of files locally using bounded workers",
        description=rules_note,
    )
    p.add_argument("--ocr-language", choices=OCR_LANGUAGES, help="enable OCR with this pack")
    p.add_argument("--preserve-formatting", action="store_true")
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--retries", type=int, default=1)
    p.add_argument("--languages", default="ar,en")
    p.add_argument("--regions", default="gcc,eg")
    p.add_argument("--domains", default="healthcare")
    p.add_argument("--scan", action="append", default=[])
    p.add_argument("--redact", action="append", default=[])
    p.add_argument("--link", action="store_true")
    p.add_argument("--ocr", action="store_true")
    models = p.add_mutually_exclusive_group()
    models.add_argument("--ner", action="store_true", help="enable configured NER models")
    models.add_argument("--multilingual-ner", action="store_true", help="use shared NER")
    p.set_defaults(func=_cmd_batch)

    p = sub.add_parser("playground", help="run the local masking playground on loopback")
    p.add_argument("--port", type=int, default=8077)
    p.set_defaults(func=_cmd_playground)

    p = sub.add_parser(
        "serve",
        help="run the REST API",
        description="Hosts other than localhost require CLOAKIX_API_KEY.",
    )
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument(
        "--allow-no-key",
        action="store_true",
        help="serve a non-local host without CLOAKIX_API_KEY (trusted proxy only)",
    )
    p.set_defaults(func=_cmd_serve)

    p = sub.add_parser("download-models", help="download NER models for offline use")
    p.add_argument("--languages", default="ar,en")
    p.add_argument("--multilingual-ner", action="store_true", help="cache shared multilingual NER")
    p.set_defaults(func=_cmd_download)

    p = sub.add_parser("entities", help="list supported identifier types")
    p.set_defaults(func=_cmd_entities)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _utf8_stdout()
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
