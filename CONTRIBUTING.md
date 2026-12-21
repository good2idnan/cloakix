# Contributing to Cloakix

Thanks for helping! Contributions of new countries, languages and identifier formats are
especially welcome.

## Development setup

```bash
git clone <your-fork-url> cloakix
cd cloakix
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"          # add ,ner to work on the NER models
```

## Before you push or open a pull request

GitHub CI runs only when started by hand. Run the same checks locally:

```bash
python scripts/check.py         # lint, security lint, format, types and fast tests
python scripts/check.py --ner   # also the model tests (downloads ~870 MB once)
```

Run `ruff format .` to fix formatting. To run the checks before every push,
enable the hook once per clone:

```bash
git config core.hooksPath .githooks
```

## Documents and playground

Use Python 3.12 and install `pip install -e ".[dev,office,pdf,vault]" hatchling uv`.
Run `cloakix playground` and try a synthetic example. Follow the
[custom pack recipe](docs/custom-packs.md) to register a new recognizer.

Generate document fixtures in a temporary directory. Reopen the result and
check for synthetic markers in visible text, hidden content, metadata and
embedded objects. For PDFs compare extracted text and rendered pixels.
Test refusal and cancellation without leaving partial output. Follow the
[reproduction steps](docs/phase-4-validation.md) before changing release tooling.

## Rules

1. **Never commit real personal data.** Tests and examples must use fictitious values.
   Generate valid check digits with the helpers in `tests/conftest.py`.
2. Every new recognizer needs tests for what it **should** find and what it **should not**
   find (false positives).
3. Keep the core (`src/cloakix/*.py`, `recognizers/`) free of third-party dependencies.
   Heavy dependencies belong in optional extras.
4. Explain the source of any ID format or checksum rule in the code comment.

## Adding a country, language or domain

See [docs/extending.md](docs/extending.md). In short: add one file under `regions/`,
`languages/` or `domains/`, register it in that package's `__init__.py`, and add tests.

## Commit messages

Use short, imperative messages, e.g. `Add Jordan national ID recognizer`.
