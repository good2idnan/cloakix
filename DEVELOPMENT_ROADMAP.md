# Cloakix development roadmap

## Four-phase plan

Updated 21 December 2026. **The initial Phase 4 implementation merged into `main` through
[pull request #1](https://github.com/good2idnan/cloakix/pull/1).
The local workflow matrix passes. Hosted verification remains open.** Phase 3
language pilots continue separately. Each phase links to its task list and
acceptance criteria.

| Phase | Status | Scope and remaining work |
|---|---|---|
| [1. Multilingual foundation](#phase-1) | Implemented, review pending | Language routing, custom detectors, Urdu and Roman Urdu rules, Pakistan formats and offline benchmarks. Validate the experimental packs with independent reviewers. |
| [2. Reversible masking and LLM gateway](#phase-2) | Local privacy review complete | See the [findings and fixes](docs/phase-2-privacy-review.md). Independent review and deployment checks remain open. |
| [3. International expansion](#phase-3) | Pilot in progress | Hindi, French, German and Spanish have experimental language support. Improve standalone Hindi names, validate mixed-language text and add country-specific formats for India, the UK, the US and European countries. |
| [4. Documents, deployment and community](#phase-4) | Merged into `main`, release checks pending | [Seven file formats and batch jobs](docs/documents.md), [playground and release rehearsal](docs/phase-4-validation.md). Track [remaining Debian findings](docs/phase-4-security-review.md), verify hosted CI and test publishing on a staging index. |

### Phase 4 milestone

Use `cloakix file visits.csv masked.csv --redact account --scan notes` on a
synthetic CSV. This removes the entire account field and detects identifiers in
notes. Other columns pass through. Follow the [file guide](docs/documents.md)
for nested paths, Office copies, PDF limits, multilingual OCR and the memory benchmark.
Follow the [playground setup](docs/phase-4-validation.md#local-playground) for
the API, Office, PDF and optional NER extras. Open **Documents**
to compare file previews or **Text** to try the eight language examples.

### Phase 2 milestone

[Phase 2 commit e52a55f](https://github.com/good2idnan/cloakix/commit/e52a55fd604a1c4ff52b14aec93d333a5ab2413a)
was pushed to `main`.

Run `python examples/gateway.py` from an installed checkout to see a masked
email round trip with the local echo provider. The [gateway guide](docs/gateway.md)
also demonstrates authenticated HTTP sessions. The standard masking API remains
irreversible.

The [local privacy review](docs/phase-2-privacy-review.md) covers the gateway,
session stores and local models. Before deployment, verify the remaining
[Phase 2 checks](#phase-2) with the identity and storage owners.

### Before the next release

The [document playground follow-up](docs/phase-4-validation.md#document-playground-checks)
passed **711 tests with 95% coverage**. One known rare Arabic name remains an expected failure. The
[local Linux and Windows matrix](docs/phase-4-validation.md#pull-request-checks)
passed. An account billing lock stopped the
[PR rerun](https://github.com/good2idnan/cloakix/actions/runs/49996554447/attempts/2)
and the [merge run](https://github.com/good2idnan/cloakix/actions/runs/50732430422)
before any steps ran. CI now runs only when started by hand, so pushes do
not show failed runs. `python scripts/check.py` runs the same checks locally.
Once GitHub restores access, run
[CI on main](https://github.com/good2idnan/cloakix/actions/workflows/ci.yml?query=branch%3Amain).
The [release checklist](#release-checks-and-phase-1-approval) tracks clean-install
verification, hosted CI and review of API privacy behavior. Independent language
review on fresh examples also remains open.

### Evaluation history

The [six-language pilot](docs/multilingual.md) adds rules and an optional shared
DistilBERT checkpoint for Urdu, Roman Urdu, Hindi, French, German and Spanish.
The [initial evaluation](benchmarks/LANGUAGES.md) exposed two Hindi names and one
Urdu name. In the [retest](benchmarks/SOUTH_ASIAN.md), the revised rules and shared
model matched all 54 annotated values exactly and left all 18 clean documents unchanged.
This set now serves as regression coverage. The earlier Phase 1 baseline and results
below refer to the original pilot.

The [CPU pilot](benchmarks/REPORT.md) tested nine configurations. Expanded rules with
the existing NER models matched 36 of 39 held-out mentions. Three of 33 sensitive
documents still leaked information. Keep Urdu and Pakistan opt-in pending review.

### Original planning assumptions

The estimates and quality thresholds below are planning proposals. The
[implementation checklist](#5-prioritized-implementation-checklist) tracks results.

| Decision | Recommendation |
|---|---|
| First milestone | Establish the baseline and frozen test protocol in 8–15 engineering days. |
| Phase 1 scope | Budget 44–81 engineering days for F1–F7, excluding external reviews and new model training. Keep the Python core dependency-free. |
| Language sequence | Prepare for Hindi now, release Urdu and Pakistan first, then Hindi and India, French and German, and finally Spanish. |
| Model decision | Retain both current models. Compare alternatives on CPU using accuracy, leakage, latency, memory and license criteria. |

[Inventory](#1-what-exists-today) · [Risks](#2-findings-that-change-the-order-of-work) · [Architecture](#3-proposed-architecture) · [Model evaluation](#4-model-selection-and-evaluation) · [Checklist](#5-prioritized-implementation-checklist)

## 1. What exists today

This inventory and the risk review describe the pre-Phase 1 checkout. The
[checklist](#5-prioritized-implementation-checklist) tracks subsequent changes.

**Review scope.** GitHub `main` and local `HEAD` both point to
[2b04e07](https://github.com/good2idnan/cloakix/commit/2b04e074c844d2212dd39aea58675ec15b2a5687),
version 0.1.7. The working tree also contains local overlap, iterator and performance fixes,
four additional regression cases and updated README motion assets. The results below include
those changes. The sibling playground, design notes and historical evaluation reports are
outside the Git repository.

### Architecture

```mermaid
flowchart LR
    A[Python, CLI or FastAPI] --> B[Masker]
    B --> C[Normalize and map offsets]
    C --> D[Rules, context and validators]
    C --> E[Script runs and optional NER]
    C --> F[Known values]
    D --> G[Filter and resolve overlaps]
    E --> G
    F --> G
    G --> H[Map spans to original text]
    H --> I[Entity metadata]
    H --> J[Per-call replacements]
    J --> K[Masked text and metadata]
```

[Masker](src/cloakix/masker.py) builds recognizers from three independent pack registries.
Language and domain context terms are pooled. Rules scan the normalized text. Only the
optional named entity recognition (NER) models use the script segments. The local
[merger](src/cloakix/merge.py) covers the union of overlapping detections and selects one
type. [Replacement](src/cloakix/operators.py) runs against original text. This separation
lets new detectors reuse the existing output and offset contracts.

### Feature inventory

| Area | Status | Evidence and remaining work |
|---|---|---|
| Python and packaging | Implemented | Typed Python 3.10+ rules engine with zero mandatory runtime dependencies. NER, PDF and framework extras require Python 3.11+. Hatchling, Apache-2.0. [Package](pyproject.toml) · [Exports](src/cloakix/__init__.py) |
| Languages and regions | Partial | Arabic and English, six GCC countries and Egypt, plus healthcare. Packs can be selected separately. Shared-script language identification, Urdu, Hindi, French, German and Spanish packs are missing. [Packs](src/cloakix/packs.py) · [Regions](src/cloakix/regions/__init__.py) |
| Detection | Implemented with limits | 19 types, 18 masked by default. Names, locations, organizations (opt-in), phone, email, URL, social handle, IP, national ID, passport, MRN, insurance, reference, generic ID, card, IBAN, bank account, date and address. Checks range from checksums to patterns and context. [Catalog](src/cloakix/entities.py) · [Rules](docs/entities.md) |
| Entity gaps | Partial | Dates lack a separate birth-date label. Address coverage centers on P.O. boxes and contextual postal codes. Employee and customer IDs may receive generic tags. Dedicated credentials, API keys, access tokens, passwords, MAC addresses and tax ID types are missing. |
| Regional expansion | Partial | The IBAN validator already knows lengths for Pakistan, the UK, France and Germany. A generic international phone fallback also exists. Those countries still need dedicated rules for national IDs, local phones, passports, tax records and addresses. [Validators](src/cloakix/validators.py) · [Phones](src/cloakix/recognizers/phone.py) |
| Models and offline use | Partial | Two revision-pinned token classifiers, CPU default, Python device option, lazy load or preload, model download CLI and offline Docker runtime. Multilingual model selection, shared model reuse, GPU validation and reproducible resource comparisons remain open. [Model adapter](src/cloakix/ner/transformers_ner.py) |
| Masking and policy | Partial | Per-call tags, type tags, redaction, partial masking, keyed HMAC, entity selection, per-type operators, known values and a global threshold. Numbering restarts per text. No session vault, authorized restoration, directional policies or block decisions. [Usage](docs/usage.md) |
| Extensions | Partial | Recognizer, pattern and context interfaces exist. Contributors edit registries, the entity catalog and priority list. Applications lack a documented, isolated runtime registration interface. [Guide](docs/extending.md) · [Interfaces](src/cloakix/recognizers/base.py) |
| Service and batch | Partial | FastAPI provides mask, batch, analyze, entity discovery and health. Optional shared API key on the three POST routes, startup preload and input limits. The CLI supports mask, entities, download-models and serve. Tenant identity, authorization, rate enforcement, readiness and privacy-safe audit events remain open. [API](src/cloakix/api/app.py) · [CLI](src/cloakix/cli.py) |
| Gateway and integrations | Missing | No provider proxy, conversation or tool scanning, output policy, streaming controls, LangChain or LangGraph integration. The existing REST client calls Cloakix. |
| Files | Partial | TXT through CLI arguments or stdin and batches of strings. JSON serialization is available. Nested document traversal, column policies, streaming file I/O, CSV, Excel, PDF and DOCX adapters remain open. |
| Delivery and community | Partial | Non-root CPU image, health check, examples, usage, API and extension guides, contribution and security policies, changelog and a recorded demo. A separate local playground exists. Release automation, package smoke tests, dependency scanning and a reproducible benchmark suite are missing from the tracked workflow. [Dockerfile](Dockerfile) · [CI](.github/workflows/ci.yml) · [Examples](examples) |

### Verification and limits of the evidence

- **306 tests passed** on Windows with Python 3.12.11, including 45 real-model tests run
  from the offline cache. Statement coverage was **96%**. Ruff lint, formatting and mypy
  passed. The environment used PyTorch 2.14.1 and Transformers 5.19.0. Coverage measures
  exercised code. Identifier recall requires labeled examples.
- To repeat after installing `.[dev,ner]` and caching both models, set `HF_HUB_OFFLINE=1`,
  `HF_HUB_DISABLE_TELEMETRY=1`, `OMP_NUM_THREADS=2` and `PYTHONIOENCODING=utf-8`.
  Run `python -m pytest -o addopts= --cov=cloakix --cov-report=term -q`,
  `ruff check .`, `ruff format --check .` and `mypy`. The empty override includes the NER
  tests that the normal pytest configuration excludes. [Tests](tests) · [Configuration](pyproject.toml)
- Hosted CI defines Python 3.10–3.13 on Windows and Ubuntu. The latest push run for the
  reviewed commit failed before test steps ran. Verify runner availability and rerun before
  release. The full matrix, GPU inference and Docker build remain unverified in this review.
  [GitHub Actions run](https://github.com/good2idnan/cloakix/actions/runs/39638700461)
- The [README](README.md#performance) reports **99.3%** on 750 synthetic comments. A
  workspace report for **0.1.1** records 760 of 765 identifiers masked and five of 600
  sensitive comments with a leak. The original runner and results sit outside this repository.
  Treat those numbers as historical context. Current multilingual accuracy, throughput and
  memory use still need measurement.

## 2. Findings that change the order of work

| Priority | Finding | Recommended action and evidence of completion |
|---|---|---|
| P0 | Published overlap resolution can discard part of a longer identifier. The local fix covers the combined span. A single winning type can still obscure a stricter policy attached to another match. | Review and release the local fixes separately. Preserve all contributing types internally for future policy decisions. Test nested, crossing and adjacent spans, partial operators and original offsets. [Merger](src/cloakix/merge.py) · [Regression cases](tests/test_masker.py) |
| P0 | Discovery and enforcement share configuration. `analyze()` filters by enabled types and threshold before returning results. An API caller can choose a replacement operator. Partial masking intentionally reveals characters. | Keep existing SDK behavior. Give the gateway a separate, server-owned policy over all candidate evidence. Reject invalid thresholds, unknown modes and attempts to weaken mandatory decisions. [Masker](src/cloakix/masker.py) · [API](src/cloakix/api/app.py) |
| P0 | The API key is optional and shared. Parsed input defaults cap each text at 20,000 characters, batches at 100 items and 100,000 characters, and known values at 200 entries of up to 200 characters. Error details retain validation messages and locations, which can contain client-supplied keys. The basic example prints original spans. | Document local-only defaults, enforce request-byte and rate limits at ingress, use authenticated tenant identity for shared deployments and allowlist error and audit fields. Test with synthetic markers across application, proxy and exception logs. [Example](examples/basic_usage.py) · [Security policy](SECURITY.md) · [OWASP logging](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) |
| P1 | Script choice substitutes for language identification. In local checks, an Urdu sentence routed to `ar`, French to `en` and a Devanagari sentence produced no NER segment. Name, city and known-value boundaries also use narrow Arabic or ASCII ranges. | Improve routing and each boundary consumer together. Test mixed scripts within one token, accents, combining marks, Urdu letters, Devanagari digits, right-to-left punctuation and uncertain segments. [Segments](src/cloakix/segments.py) · [Names](src/cloakix/recognizers/names.py) · [Cities](src/cloakix/recognizers/cities.py) · [Known values](src/cloakix/recognizers/known.py) |
| P1 | Normalization maps individual characters through compatibility normalization and removes selected controls. Expansions can share one original index. Arabic spelling folds and removed joiners can change distinctions in new languages. | Keep original text immutable. Use language-specific matching views, validate ordered, non-overlapping original spans after projection and test exact slicing before release. [Normalization](src/cloakix/normalize.py) |
| P1 | NER ignores words longer than 64 characters and chunks by 1,000 characters without overlap. Token counts vary by language. Many short script runs create many model calls. | Measure missing coverage and boundary effects. Use token budgets, overlapping windows and deterministic deduplication. Continue whole-text rules. Report incomplete scanning to strict callers. [NER adapter](src/cloakix/ner/transformers_ner.py) |
| P1 | Inference holds a per-recognizer lock. Lazy loading changes process-wide settings outside that lock. Batch masking loops serially, and model copies consume memory per worker. | Serialize first load and global-setting changes, share one model per revision and device in a process, bound queues and measure microbatches. Verify order, peak memory and concurrent cold starts. [Adapter](src/cloakix/ner/transformers_ner.py) · [Batch implementation](src/cloakix/masker.py) |
| P1 | The hash operator truncates HMAC to 12 hex digits (48 bits). Values are linkable under a shared key. Normalized spellings can coincide. | Preserve the legacy output contract. Keep hashes out of restoration and identity keys. Introduce a separately versioned, tenant-scoped option for high-volume linkage if needed. [Operators](src/cloakix/operators.py) |
| P1 | NER auto-detection checks for Transformers. Offline readiness also depends on PyTorch and cached revisions. The API imports Pydantic v2 functions via a transitive dependency. Docker uses a moving base tag and open-ended package constraints. | Declare direct runtime requirements, validate configuration on startup and test minimum and current supported dependencies. Pin deployment artifacts, verify licenses and hashes, scan builds and exercise offline startup with present and missing assets. [Package](pyproject.toml) · [Image](Dockerfile) |

P0 items precede external processing or the next affected release. P1 items belong in the
foundation work or must be resolved before the affected capability ships. Report sensitive
findings privately through [SECURITY.md](SECURITY.md).

## 3. Proposed architecture

### Compatibility and extension points

1. **Keep the public entry points.** Preserve `Masker`, `mask()`, `analyze()`, `mask_batch()`,
   `Entity`, `MaskResult`, CLI defaults, the current REST schemas and the default
   `ar,en` / `gcc,eg` / `healthcare` configuration. New packs and heavyweight services
   are opt-in. Add keyword-only options and contract tests for existing callers.
2. **Separate language from country.** Keep a common normalized view and its offset map.
   Detect script runs, then score only enabled languages using local word and character
   evidence. Honor explicit hints. Preserve unknown and mixed runs for whole-text rules
   and an optional shared multilingual model. Never choose a country from language alone.
   Keep the old route available during comparison. [Unicode scripts](https://www.unicode.org/reports/tr24/) · [Text segmentation](https://www.unicode.org/reports/tr29/)
3. **Extend the existing packs.** Give each masker an immutable snapshot of entity
   definitions, priorities, recognizer factories, patterns and context terms. Validate
   conflicts during construction. Allow trusted application code to register new packs
   without process-global mutation. Use this same catalog for API discovery and validation.
4. **Separate detection from policy.** Add an internal candidate stage before filtering
   and merging. Retain source, score, type and span for every contributor. The legacy
   path keeps its current selection. A policy path considers all protected types, resolves
   conflicts conservatively, then renders once. A shared score across rules and models
   is a heuristic. Calibrate thresholds per recognizer and language on development data.
5. **Keep state and transport optional.** The core imports neither providers nor a
   database. Thin file, API and framework adapters call the same engine. A model adapter
   accepts text windows plus offsets and returns the existing `Detection` type. Extend
   `NerModelSpec` with backend, tokenizer, supported languages and artifact metadata
   only when a second backend needs them.

### Proposed module layout

Extend the existing package incrementally. The tree shows proposed additions and the modules they reuse.

```text
src/cloakix/
  masker.py, types.py, entities.py, merge.py, operators.py   existing public path
  normalize.py, segments.py, routing.py                     spans and language decisions
  packs.py, registry.py                                     per-instance extensions
  languages/{ar,en,ur,hi,fr,de,es}.py                       context, titles, language rules
  regions/{pk,in_,gb,us,fr,de,es}.py                        new packs beside GCC and Egypt
  domains/healthcare.py, recognizers/                        reuse rules and validators
  ner/{spec,transformers_ner,gliner_backend,runtime}.py     optional model adapters
  policy/{rules,decision}.py                                pure policy evaluation
  sessions/{service,memory,encrypted_store}.py              optional authorized restoration
  gateway/{service,providers,streaming}.py                  transport and payload checks
  integrations/{langchain,langgraph}.py                     optional framework adapters
  documents/{text,csv_io,json_io,xlsx,pdf,docx}.py          format-specific readers and writers
  api/                                                      existing routes plus opt-in routers
benchmarks/{datasets,adapters,metrics,reports}/             manifests, scoring and reports
tests/{contracts,multilingual,policy,gateway,documents}/    additions beside current tests
examples/playground/                                        optional local developer app
```

The India pack can use `in_.py` internally and expose region code `in`. Country codes and
language codes have separate registries.

### Privacy boundary for Phase 2

```mermaid
flowchart TD
    A[Authenticated application] --> B[Parse supported content and history]
    B --> C[Local detection and input policy]
    C -->|Blocked or incomplete| D[Return a safe error]
    C -->|Approved masked payload| E[Provider adapter]
    E --> F[Buffer, scan and apply output policy]
    F -->|Unsafe or incomplete| D
    F -->|Masked answer| G[Application]
    F -->|Explicit permission| H[Local restoration service]
    H --> G
    C -. Optional mappings .-> V[(Scoped vault)]
    H -. Authorized lookup .-> V
```

- **Policy.** Support detect, allow, mask, redact and block by direction, entity, confidence,
  tenant and destination. A strict external route blocks unsupported inputs, unavailable
  mandatory detectors or policy errors. Detection-only and allow decisions cannot override
  its protection requirements. Offer local-only processing when raw-data egress is unacceptable.
- **Session.** Keep irreversible replacement as the default. For an authorized session,
  assign stable opaque tokens to exact originals. Bind mappings to authenticated tenant,
  session, purpose and expiry. Limit restoration to tokens issued for the permitted exchange.
  Literal input tags, fabricated tokens and expired mappings confer no authority. Never restore
  secrets, tool arguments or outbound provider requests. Authorize each restoration independently.
- **Storage.** Start with bounded memory, expiry checks on reads, automatic cleanup and
  explicit deletion. Persistent storage requires authenticated encryption, separate key
  management, rotation, atomic writes, expiry and deletion tests. Keep plaintext, prompts,
  responses, keys and reversible tokens out of telemetry. [OWASP storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cryptographic_Storage_Cheat_Sheet.html)
- **Gateway.** Begin with the text-only subset of `POST /v1/chat/completions` and a local
  test provider. Resolve provider credentials from deployment secrets inside the adapter.
  Inspect system messages, history, retrieval context, supported structured
  fields, tool calls and results. Validate responses before release. In strict mode buffer
  the full response, enforce a size bound and scan it before emitting any chunks. Reject
  unsupported streaming or multimodal content explicitly. Retries may reuse only the
  approved masked payload. [OWASP sensitive information disclosure](https://genai.owasp.org/llmrisk/llm022025-sensitive-information-disclosure/)

Restorable or linkable data is **pseudonymized**. Anonymization requires assessing whether
people can still be identified from the released data and other available information.
Masking alone cannot guarantee complete detection, anonymity or compliance.
[ICO guidance](https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/data-sharing/anonymisation/)

## 4. Model selection and evaluation

### Candidates to compare

Keep the existing two models as the reference. **Evaluate GLiNER Multi v2.1 first** for
flexible multilingual labels, alongside an Urdu-specific XLM-R checkpoint if its training
provenance is cleared. Measure the complete rules-plus-model pipeline. The trade-offs below
were hypotheses for evaluation. The [Phase 1 comparison](benchmarks/REPORT.md)
records the available candidates and [remaining exclusions](benchmarks/README.md).

| Candidate | Role and license evidence | Trade-off to verify |
|---|---|---|
| Current rules, known values and city lists | Default baseline with no ML dependency. A second run enables the existing Arabic and English models. | Fast offline path for structured identifiers. Untitled names and unfamiliar locations need separate recall measurements. |
| CAMeLBERT-Mix NER and dslim BERT-base NER | Keep the pinned Arabic and English checkpoints. Model cards declare Apache-2.0 and MIT respectively. The repository records revisions and ships license texts with Docker. [Arabic](https://huggingface.co/CAMeL-Lab/bert-base-arabic-camelbert-mix-ner) · [English](https://huggingface.co/dslim/bert-base-NER) · [Notices](NOTICE) | Existing filters and tests protect domain behavior. Two loaded models have separate startup and memory costs. Evaluate Gulf, Egyptian, English and mixed notes independently. |
| GLiNER Multi v2.1 | Optional zero-shot candidate with configurable labels. The v2.1 card declares Apache-2.0. The older `gliner_multi` card declares CC BY-NC 4.0. Pin the exact checkpoint. [v2.1](https://huggingface.co/urchade/gliner_multi-v2.1) · [Earlier checkpoint](https://huggingface.co/urchade/gliner_multi) | Test label names and count on development data. Record the effect on CPU latency, memory and precision. The multilingual label alone gives no Urdu accuracy estimate. |
| Urdu CLASSER XLM | Urdu-specific XLM-R NER candidate. Both cards display MIT. The linked dataset narrative lists five languages and omits Urdu. Confirm the exact training subset, rights and label mapping before adoption. [Model](https://huggingface.co/prachuryyaIITG/Urdu_CLASSER_XLM) · [Dataset](https://huggingface.co/datasets/prachuryyaIITG/CLASSER) | Useful specialist comparison. Larger weights and a separate runtime increase deployment cost. General NER labels require mapping and domain testing. |
| XLM-R base | MIT multilingual encoder. Consider fine-tuning a shared token classifier only if ready-made candidates miss agreed quality targets. [Model card](https://huggingface.co/FacebookAI/xlm-roberta-base) | Requires licensed labeled spans, training, calibration and maintenance. Measure whether shared weights reduce total memory across enabled languages. |
| Multilingual MiniLM | MIT encoder and optional CPU-focused student. The card specifies an XLM-R tokenizer with a BERT architecture. [Model card](https://huggingface.co/microsoft/Multilingual-MiniLM-L12-H384) | Requires an NER head and training or distillation. Test tokenizer offsets and compare full precision against an optional quantized build for recall loss and peak memory. |
| IndicNER | Hindi specialist for Phase 3. The card lists Hindi among 11 languages and declares MIT. Its linked Naamapadam dataset displays CC0-1.0. [Model](https://huggingface.co/ai4bharat/IndicNER) · [Dataset](https://huggingface.co/datasets/ai4bharat/naamapadam) | Compare Hindi names and places against the shared model. Test Hindi–English switching independently. |

For each candidate, record the exact revision, tokenizer, label map, artifact hashes, model
and dataset terms, redistribution obligations and approved uses. Check upstream data and
training rights separately from model-card metadata. Keep unresolved assets out of distributed
images. Make downloads explicit and verify cached CPU startup with networking disabled.
Run optional GPU trials on separate hardware and publish their configurations.

### Reproducible benchmark protocol

1. **Create a development set and a locked holdout.** Generate fictitious records with
   reviewed original-text spans and clean controls. Split by template family and identity
   before generation, record seeds, deduplicate across splits and publish manifests and
   checksums. Require fluent review for each language and a dated license and provenance record for every dataset. Keep patient and enterprise records
   out of examples, datasets and reports.
2. **Cover the difficult cases.** Include Arabic dialects, English, Urdu, Roman Urdu,
   Devanagari, Arabic–Urdu and Urdu–English switches, short ambiguous names, names inside
   contact details, malformed numbers, punctuation, accented text, marks, joined words,
   long inputs and negatives such as prices, dates and medication amounts. Track language,
   region, script, entity, identifier format and evidence source independently.
3. **Use REDACT as a separate external comparison.** Its published locked sample has 1,000
   records across 25 language variants, including Arabic, English and Hindi. Urdu is absent.
   Its gated, custom dataset terms permit defensive evaluation subject to conditions. Use
   an approved local copy, record its version and preserve applicable notices. Keep it out
   of training and tuning. Report its overlap metric separately from the stricter checks
   below. [Dataset and splits](https://huggingface.co/datasets/guneeshv/REDACT-PII-Benchmark) · [Terms](https://huggingface.co/datasets/guneeshv/REDACT-PII-Benchmark/blob/main/LICENSE)
4. **Compare like for like.** Run rules-only, current NER, each candidate plus the same rules,
   standalone [Presidio](https://github.com/microsoft/presidio) and a standalone
   [GLiNER PII detector](https://huggingface.co/knowledgator/gliner-pii-base-v1.0).
   Pin each engine and its language assets. Publish label mappings, supported-language
   coverage, exclusions and both common-label and full-task scores. Mark unsupported
   combinations explicitly. Hold hardware, input lengths, thread counts and batch sizes fixed.
5. **Freeze before scoring.** Select models, prompts, thresholds and budgets on development
   data. Record the commit, local diff status and environment. Run the locked set once per
   frozen candidate. If results drive design changes, use a fresh holdout for confirmation.
   Release aggregate reports with counts, uncertainty and known limitations.

| Measure | Definition |
|---|---|
| Exact detection | Match each predicted type and original `[start, end)` to at most one gold span. Report precision, recall, F1 and false-negative rate `FN / (TP + FN)` by language, entity and mixed-language slice, with micro and macro summaries. |
| Over-masking | Report clean-record false-positive rate as changed clean records divided by all clean records. Also report the fraction of non-sensitive characters masked. Mark empty denominators as unavailable. |
| Leakage | Count required mentions with any protected characters left visible, divided by required mentions. Also count sensitive documents with any such leak divided by sensitive documents. Evaluate final rendered output, including partial matches and repeated mentions. Report 95% intervals by document and test full and partial masking policies separately. |
| Performance | Report cold load, warm p50/p95/p99 latency, documents and characters per second, CPU time, peak resident memory and optional GPU memory. Include hardware, versions, workload size, warm-ups, repetitions, concurrency and error counts. |

**Proposed release targets.** For supported full-masking profiles, start with ≥99.5%
recall for checksum-validated identifiers, ≥99% for phones, email and labeled MRNs, ≥97%
person recall per supported language, ≤1% sensitive-document leakage and ≤3% non-sensitive
characters removed. Freeze thresholds, sample sizes and allowable uncertainty before opening
the holdout. A sparse slice stays experimental. Publish measured precision alongside recall.

For established profiles, limit the recall drop to 0.5 percentage points per language.
Cap increases in warm p95 latency and peak memory at 10% each relative to the frozen
reference on identical hardware. These are proposed limits for regression testing.
Prefer the lowest CPU and memory cost among candidates meeting these gates. Retain the
existing defaults if none qualifies.

## 5. Prioritized implementation checklist

Each estimate is **engineering days for one experienced contributor**, including tests and
documentation. S is 1–3 days, M is 4–7, L is 8–15 and XL is 16–30. Ranges exclude external
reviews, hosted compute, annotation procurement and waiting time. Per-pack and per-provider
estimates repeat for each item. Work is ordered by dependency within each phase. Link each
completed item to a reviewed change and its test or evaluation evidence.

### Release checks and Phase 1 approval

- [x] **R0** Review published code and the local working tree, packs, dependencies, model declarations, documentation, tests and workflow status. Record results above.
- [ ] **R1** Review the pending masking and performance fixes independently of the demo changes. Verify CLI, API and SDK outputs on a clean checkout of the intended release. **S** · Requires maintainer review.
- [ ] **R2** Restore hosted execution and record a passing CI run on `main`.
  - [x] Add the [offline API and model check](.github/workflows/release-checks.yml) for the two pinned checkpoints.
  - [x] Push Phase 4 and trigger the [PR workflow](https://github.com/good2idnan/cloakix/actions/runs/49989660666). The [job annotation](https://github.com/good2idnan/cloakix/actions/runs/49989660666/job/154089961203) reports an account billing lock. No job executed a step.
  - [x] Pin Node 24 versions of checkout and setup-python, disable persisted Git credentials and validate both workflow files with actionlint.
  - [x] Make CI manual-only while Actions is locked. Run the same checks locally with
    `scripts/check.py`, optionally from the `.githooks/pre-push` hook.
  - [ ] Restore GitHub Actions access and verify all 12 hosted jobs on the latest commit. Keep local test evidence separate from hosted acceptance.
- [ ] **R3** Correct privacy claims and examples, clarify optional model downloads, eliminate echoed input from validation details and validate service configuration. **M** · Requires API compatibility tests and review of error contracts.
- [x] **R4** Maintainer approved Phase 1, including the proposed language sequence and benchmark criteria, on 14 December 2026.

<a name="phase-1"></a>

### Phase 1 · Multilingual foundation

**Proposed sequence.** The language priorities put Hindi in the first group, while the
implementation phases schedule its release in Phase 3. Include Devanagari, Hindi digits,
offset fixtures and Hindi model screening in Phase 1. Ship Urdu and Pakistan first. Make
Hindi and India the first Phase 3 release, followed by French and German, then Spanish.

- [x] **F1** Established [synthetic v1](benchmarks/datasets/v1/manifest.json), [metrics](benchmarks/metrics.py), [CPU runner](benchmarks/run.py) and the pre-Phase 1 [rules](benchmarks/results/dev-rules.json) and [NER](benchmarks/results/dev-ner.json) baselines on 14 December 2026. Reference is 2b04e07 with the [pending fixes](benchmarks/reference.patch).
  - [ ] Obtain independent fluent review of the synthetic labels before using the pilot for release decisions.
- [x] **F2** Added per-request hints, [script routing](src/cloakix/segments.py), shared-script cues, undetermined runs, Devanagari digits, Unicode boundaries and [original-offset tests](tests/test_routing.py).
- [x] **F3** Added [instance-scoped recognizer packs](docs/custom-packs.md) for patterns, context, types, priorities and recognizers. [SDK and API isolation tests](tests/test_packs.py) pass.
- [x] **F4** Added experimental [Urdu rules](src/cloakix/languages/ur.py), healthcare terms, titles and introductions. Roman Urdu is a separate [evaluation slice](benchmarks/results/dev-expanded.json).
  - [ ] Obtain fluent Urdu review of the boundaries and Roman Urdu pilot before promotion.
- [x] **F5** Added the opt-in [Pakistan pack](src/cloakix/regions/pk.py). [Format evidence and scope](docs/urdu-pakistan.md) cover identity, phones, cities, IBAN, passports, tax and postal codes. [Pack tests](tests/test_urdu_pakistan.py) pass.
- [x] **F6** Added [serialized startup and shared pipelines](src/cloakix/ner/transformers_ner.py), 32-token overlap and four-run inference batches. [Concurrent startup and retry tests](tests/test_ner_runtime.py) and [real offline window tests](tests/test_ner.py) pass.
- [x] **F7** Recorded a [nine-profile CPU comparison and recommendation](benchmarks/REPORT.md) with original and expanded profiles, Presidio, GLiNER PII and GLiNER Multi v2.1. [Model artifacts](benchmarks/artifacts.json) and [license decisions](benchmarks/README.md) are documented. No new model is distributed.
  - [ ] Follow up separately on gated IndicNER and REDACT access and Urdu CLASSER training provenance. XLM-R and MiniLM would require a separate training decision.
  - [x] Investigate Urdu registration labels, untitled names and Roman Urdu false positives. See the [pilot](benchmarks/LANGUAGES.md) and [follow-up](benchmarks/SOUTH_ASIAN.md).
  - [ ] Before promotion, review default rules latency and validate on fresh, independently reviewed data.

For Pakistan, start with the official 13-digit identity-number guidance, the national
numbering plan and the State Bank's IBAN guidance. Use context for ambiguous forms.
Require a documented source for each checksum. Treat format matches as evidence for masking, without inferring that a number was issued. [FBR registration guide](https://iris.fbr.gov.pk/templates/IRIS_Registration_2.0_User_Manual.pdf) · [ITU Pakistan plan](https://www.itu.int/oth/T02020000A1/en) · [State Bank of Pakistan](https://www.sbp.org.pk/circulars/psd-circular-no-02-of-2012)

**Acceptance**

Local verification on 14 December 2026 used Windows and Python 3.12.11.
With `HF_HUB_OFFLINE=1`, `python -m pytest -o addopts= --cov=cloakix -q` passed
378 tests with 96% statement coverage. Ruff lint and formatting, mypy and
`git diff --check` passed. The hosted matrix remains a separate release check.

- [x] Existing contracts and regression cases pass locally. Installed the wheel offline with no dependencies and verified the SDK and CLI with Torch and Transformers absent. [Independent pack tests](tests/test_urdu_pakistan.py) cover Urdu with GCC regions and English with Pakistan.
- [x] [Gold offsets](benchmarks/test_metrics.py), [mixed-script and combining marks](tests/test_routing.py), [expansion overlap](tests/test_packs.py) and [model windows](tests/test_ner.py) pass. [Routing limitations](docs/urdu-pakistan.md) describe ambiguity and unsupported inputs.
- [x] The [regional sources](docs/urdu-pakistan.md) and [tests](tests/test_urdu_pakistan.py) cover formats, ambiguous inputs and IBAN checksums. A [second offline CPU run](benchmarks/results/reproduction.json) reproduced all nine profiles' detection counts. [Timing variance and missed targets](benchmarks/REPORT.md#cpu-measurements) are recorded. New language and regional coverage remains experimental.

<a name="phase-2"></a>

### Phase 2 · Policy, reversible sessions and the LLM gateway

**Local pilot** · See the [guide](docs/gateway.md), [gateway tests](tests/test_gateway.py)
and [adapter tests](tests/test_gateway_adapters.py). Checked items describe the
implemented text-only scope. Deployment checks remain open below.

- [x] **G1** Evaluate input and output rules on all overlapping detections. Apply confidence thresholds and block recognized credential patterns.
- [x] **G2** Authenticate bearer keys, scope permissions by tenant and purpose, rate-limit requests and expose readiness and a metadata-only audit hook.
- [x] **G3** Add opt-in in-memory sessions with stable placeholders, expiry, quotas, deletion and one-time restoration of an exact reply.
- [x] **G4** Add an optional encrypted SQLite store with restart, transactional key rotation and stale-key checks.
- [x] **G5** Scan text history, system messages and tool results. Buffer and check the complete reply before returning JSON or server-sent events. Reject unsupported fields.
- [x] **G6** Exercise OpenAI-compatible, Ollama, Anthropic and Gemini text adapters with simulated HTTP responses.
  - [x] Check real local Ollama chat with Gemma 3 4B and Llama 3.2. See the [repeatable check](docs/gateway.md#test-with-local-ollama).
- [x] **G7** Test masked input and checked final output with a local LangChain runnable and a compiled LangGraph message graph.

**Local acceptance** · On 15 December 2026 the offline suite passed 551 tests
with 97% statement coverage on Windows with the optional integrations installed.

- [x] Verify irreversible defaults and exact synthetic round trips. Deny restoration with another tenant, purpose or session, insufficient permissions, expired state, modified text or a consumed exchange.
- [x] Check the messages received by a recording provider. Verify zero calls on blocked or unsupported input and failed input scans. Check sensitive text split across reply chunks.
- [x] Verify concurrent one-time restoration in memory and across SQLite connections. Check expiry, deletion, tamper detection, restart, rotation and rollback on interrupted rotation.

**Local Ollama baseline** · Two runs on Ollama 0.40.18 with cloud access disabled
used one synthetic sentence each for English, Arabic, Urdu, Roman Urdu, Hindi,
French, German and Spanish. The first run used the authenticated HTTP app and
the second used the SDK. The same eight sentences were reused in each run.

| Model | Inputs masked before forwarding | Protected value restored | Exact sentence restored |
|---|---:|---:|---:|
| `gemma3:4b` | 16/16 | 16/16 | 14/16 |
| `llama3.2:latest` | 16/16 | 15/16 | 14/16 |

One English reply lacked a restorable value. Three replies changed surrounding
text in Arabic, French or German. These are copy checks on a small fixture set.
They do not establish general detection accuracy or faithful transcription.
The HTTP run also verified blocked credentials and denied repeat restoration.

Two issues surfaced during live testing. A cold model exceeded the 20-second
read timeout. Loopback Ollama now allows 120 seconds. Gemma generated a
single-label mailbox that the gateway initially missed. After the fix, both
models generated single-label and dotted email addresses in separate probes
and the gateway redacted all four outputs.

**Placeholder preservation follow-up** · 15 December 2026

- [x] **G5** Add [opt-in preservation](docs/gateway.md#require-placeholder-preservation) to the SDK and HTTP API. Verify the ordered token sequence of the final user message before issuing an exchange. Reject omissions, substitutions, duplicates, reordered tokens and tokens taken from history. Test repeated values, output redaction and buffered streaming.
- [x] **G6** Keep opaque tokens. Use zero temperature and a neutral repetition penalty for Ollama requests containing those tokens. Check that other providers and requests without placeholders retain their defaults.
- [x] **G5–G6** Retest both installed models through the authenticated HTTP app and the SDK. Verify masked input before forwarding, one-time restoration and refusal of HTTP replay. Expand the [reproducible SDK check](benchmarks/ollama_gateway.py) with four multi-value cases.

Each model ran the same 12 synthetic copy requests twice, once per interface,
on local Ollama 0.40.18 with cloud disabled. The eight baseline sentences
were followed by an address pair, a repeated address, mixed Urdu and English
text, and a list of four addresses.

| Model | Inputs masked | All values restored | Placeholder occurrences restored | Exact copies |
|---|---:|---:|---:|---:|
| `gemma3:4b` | 24/24 | 24/24 | 40/40 | 24/24 |
| `llama3.2:latest` | 24/24 | 24/24 | 40/40 | 22/24 |

Both models copied all eight baseline sentences exactly on both runs.
Llama changed surrounding text in the four-address list on both runs.
All four addresses remained in order. These results cover the tested
examples only. Preservation checks do not guarantee verbatim transcription.

**Local privacy and security review** · 15 December 2026

The [review report](docs/phase-2-privacy-review.md) records the trust boundaries,
findings, fixes, tests and residual risks. The [29 new checks](tests/test_gateway_privacy.py)
passed locally with the optional dependencies installed.

- [x] **G1** Check internationalized email spans and translated credential labels in both directions. Confirm that detector errors return fixed codes.
- [x] **G2–G3** Check key replacement, tenant and purpose isolation, concurrent quotas, session revocation during scanning, in-flight cancellation and disconnect notification.
- [x] **G4** Verify storage initialization, missing key metadata, tamper rejection, deletion, expiry, rotation and rollback on interrupted rotation.
- [x] **G5–G6** Reject ambiguous JSON and unsupported bodies. Check a 63-message edit and repeat the local model runs. All 86 protected occurrences were restored across 54 requests. Llama altered one list's surrounding text. Twelve credential checks stopped before forwarding.
- [x] **G7** Inspect local callbacks and saved graph state with synthetic retrieval, history and tool results. Check captured error logs and audit fields. Add a CI job with optional integrations and simulated providers.

**Before deployment**

- [ ] **G1–G3** Obtain an independent threat model and sensitivity review. Verify identity lifecycle, transport security, deployment-wide quotas and proxy disconnects in staging.
- [ ] **G4** Verify key custody, retention, backups, rollback protection and deletion with the deployment storage owner.
- [ ] **G5–G6** Validate real target provider versions and longer editing workflows using synthetic data. Keep structured tool calls, native upstream streaming and automatic retries disabled until their privacy tests pass.
- [ ] **G7** Review intermediate model output, tool execution, checkpoints and callbacks in the intended application. Verify deployment logs, traces and metrics contain no synthetic sensitive markers.

<a name="phase-3"></a>

### Phase 3 · International expansion

The requested language work started ahead of the release sequence. Language
selection and country-specific identifier validation have independent checklists.

- [x] Research multilingual checkpoints, training-language coverage and language-specific cues.
- [x] Implement [six configurable language packs](src/cloakix/languages) and a single opt-in [shared checkpoint](src/cloakix/ner/multilingual.py).
- [x] Exercise offline SDK, CLI and API masking, including original offsets and batch order in [language tests](tests/test_language_packs.py).
- [x] Complete the [six-language evaluation](benchmarks/LANGUAGES.md) on the frozen synthetic data. Four candidate models screened, three configurations evaluated on held-out examples, 411 tests passed offline with 97% line coverage.
- [x] Reproduce the three name leaks and add [regression tests](tests/test_subject_names.py) for full spans, original offsets and batch masking.
- [x] Recognize multiword subjects in Urdu and Hindi visit and report sentences. Test time words, titles and ordinary text as negative cases.
- [x] Improve Roman Urdu introductions, informal lowercase names, routing alongside English and boundaries around instructions and insurance labels.
- [x] Compare the [revised detector](benchmarks/SOUTH_ASIAN.md) against the prior version. Both model configurations covered all 54 original held-out values and all 24 additional names with no changes to the 30 clean records. All 443 tests passed offline with 97% line coverage.
- [ ] Improve recognition of standalone Hindi names without titles or sentence context. Include clean two-word phrases to check overmasking.
- [ ] Obtain independent fluent review and resolve remaining misses before production promotion.

- [ ] **I1** Release Hindi and India first. Evaluate IndicNER, Hindi–English routing, names, regional phone, national ID, tax, passport, postal and banking rules. **L per language or region pack** · Requires F2–F7, native review and issuer documentation.
- [ ] **I2** Add UK and US packs, followed by country-specific European packs. Cover local phones, government and tax IDs, passports, postal and banking formats where applicable. **L per region** · Requires F5's validation protocol and country reviewers.
- [x] **I3 pilot** French, German and Spanish introductions, accented and compound names, healthcare and postal labels, and same-script routing are implemented locally.
- [ ] **I3 release** Validate address coverage and code-switching against reviewed corpora with independent language reviewers.
- [ ] **I4** Add distinct date of birth, street address, MAC, employee and customer identifiers and shared tax-ID semantics. **M per entity family** · Requires F3 and G1. Define compatibility with existing DATE, ADDRESS and reference tags.
- [ ] **I5** Extend benchmark slices and compare quantization and microbatching on supported CPU and optional GPU targets. **L** · Requires I1–I4 and fixed workloads.

**Acceptance**

- [ ] Every shipped pack can be independently enabled or disabled. Each format records the issuing authority, reference date, validation strength and negative examples. Language routing stays independent of region selection.
- [ ] Each supported language and mixed-language cohort has independent precision, recall, leakage and cost results. Existing Arabic and English profiles pass the frozen regression limits. Publish unresolved gaps by language and entity.
- [ ] Optimized models pass the same quality and offset tests as reference builds. Report memory, speed and any quality change for each supported device.

<a name="phase-4"></a>

### Phase 4 · Documents, deployment and community

- [x] **D1** Implement [local file masking](src/cloakix/documents) through the SDK and CLI. The [file guide](docs/documents.md) describes the supported subset.
  - [x] Stream UTF-8 TXT lines and CSV records, including quoted newlines. Reject oversized records before publication.
  - [x] Apply explicit whole-field redaction and selected free-text scans. Preserve unselected cells, field order and Unicode.
  - [x] Add bounded JSON, nested field selectors, array wildcards, escaped keys and streaming JSON Lines.
  - [x] Verify optional file-local pseudonyms across records, strict input policies, cancellation and refusal to overwrite existing files.
- [x] **D2** Add optional [Office value copies](src/cloakix/documents/office.py) for the supported XLSX and DOCX subset. [Round-trip tests](tests/test_office.py) reopen output and inspect ZIP parts.
  - [x] Scan hidden sheets. Replace formulas and cached results. Retain safe literal strings and remove links, comments, headers and source properties from workbooks.
  - [x] Join split Word runs, scan paragraphs, simple tables, headers, footers and inserted text. Discard deletions, comments and original metadata. Reject embedded media and unsupported layouts.
- [x] **D3** Add [text-only PDF reconstruction](src/cloakix/documents/pdf.py) for simple Latin text pages. Inventory metadata, attachments and image objects. [Reopen, extract and compare rendered pixels](tests/test_pdf.py). Refuse annotations, attachments and unsupported layouts.
  - [x] Keep scans disabled by default. Test opt-in local Tesseract English OCR on a single-image page and visually inspect the reconstructed output.
  - [x] Exercise English, Arabic, Urdu, Hindi, French, German and Spanish OCR on synthetic scans mixed with Latin email addresses. Combine the selected pack with English when installed.
  - [ ] Evaluate OCR accuracy on independently reviewed scans, including Roman Urdu. Complex and mixed page layouts remain unsupported.
- [x] **D4** Complete bounded batch execution and deployment guidance.
  - [x] Add single-file cancellation, atomic publication and aggregate counts without input text or paths.
  - [x] [Bounded directory jobs](src/cloakix/documents/batch.py) and CLI with per-worker backpressure, bounded I/O retries, cancellation and aggregate counts. [Tests](tests/test_document_batch.py) verify partial success and no overwrite.
  - [x] Document [operating limits and deployment guidance](docs/documents.md#directory-jobs).
- [x] **D5** Ship a [loopback playground](src/cloakix/playground) with local assets and synthetic examples. The sibling project lacked a separate license, so the packaged UI is a fresh implementation. Checked desktop and mobile layouts, all eight examples and clearing input.
  - [x] Add [document processing](docs/documents.md#playground) with drag and drop, file selection, bounded original and masked text previews, and individual downloads.
  - [x] Show batch progress, allow stopping and retries, and build ZIPs in the browser with generated names for successful results only.
  - [x] List installed OCR packs and offer opt-in scan recognition. Add the same language choices to the CLI and SDK.
  - [x] Preserve [supported formatting](docs/documents.md#formatting) in data files, Word, Excel and simple PDFs. Verify split-run masking, workbook styles, PDF geometry and OCR output.
  - [x] Verify all seven formats, a malformed file, downloads and preview clearing in Chrome. Check desktop and mobile layouts. Record [local results](docs/phase-4-validation.md#document-playground-checks).
  - [x] Share **AI + Rules** and **Rules Only** across both tabs. Show the local model status and stop on a failed AI load.
  - [x] Add automatic, Arabic + English and individual language profiles, 20 selectable categories and counts for masked and skipped matches.
  - [x] Add color highlights, redaction, identifier types and per-file numbered tags. Keep credential blocking active for every selection.
  - [x] Add setup instructions and two [README screenshots](README.md) with synthetic Arabic and English examples.
  - [x] Verify all eight language examples and a seven-format batch with cached models in Chrome. Check that changing settings invalidates old downloads.
- [ ] **D6** Verify the release with R2, an approved publishing identity and artifact review.
  - [x] [Build and install](scripts/check_release.py) a wheel and the wheel rebuilt from the source archive in separate clean environments. Compare contents, record hashes and license metadata and exercise a disposable local signature.
  - [x] Audit dependencies and scan the local Docker image. Record [findings and scope](docs/phase-4-validation.md#release-checks).
  - [x] Add [document CI](.github/workflows/ci.yml) and a [manual offline model and image check](.github/workflows/release-checks.yml).
  - [x] Run all 12 workflow jobs locally from the pushed Git archives on Windows and Ubuntu 26.04. Core, document packaging and gateway checks passed.
  - [x] Recheck Phase 4 on 21 December and merge [PR #1](https://github.com/good2idnan/cloakix/pull/1) into `main`. The [merge commit](https://github.com/good2idnan/cloakix/commit/0afb0d35b9a9d1d851b6e611b4a815b8db4f7443) matches the locally tested tree.
  - [x] Trace all 48 Python advisories to the obsolete filelock and orjson dependency paths. The all-extras audit after the test client update found **0 matches in 125 packages**. The [review](docs/phase-4-security-review.md) lists the affected versions and upgrade guidance.
  - [x] Review the 197 Debian package matches and remove unused components from the API image. The [final scan](docs/phase-4-security-review.md#api-container) found **45 matches across 24 advisory IDs**, down from 98 IDs. No high or critical matches remain.
  - [x] Verify all native Python extensions and both pinned models in the [read-only offline API test](scripts/check_image.py). Confirm health checks, API-key enforcement and masking.
  - [x] Retest the 3.10 core, 3.11 framework stack and 3.12 offline model suite. Add compatibility checks to CI. Keep weights-only loading for the Arabic model.
  - [ ] Track 28 medium, 12 low and 5 unknown Debian matches. No fixed version was listed on 17 December. Review updates to the pinned base and runtime libraries, rebuild, rescan and document the release decision.
  - [ ] Revalidate the Arabic checkpoint before allowing PyTorch 2.16+. Reassess the framework clients before the temporary serializer's support window ends in May 2027.
  - [ ] Complete R2 and run the separate manual image and dependency workflow on GitHub.
  - [ ] Approve the inventory and test a trusted or signed release on a staging index.
- [x] **D7** Add [reproduction steps, architecture, examples and extension guidance](docs/phase-4-validation.md). Update README, contribution guide, security policy and unreleased changelog. Public release remains gated by D6.

**Acceptance**

- [x] The [34 core file tests](tests/test_documents.py) cover unselected values, row order, types, Unicode, quoted newlines, nested arrays, consistency and failure handling. The [CSV memory check](benchmarks/document_memory.py) verified 512 and 8,192 rows. The larger 33,870,612-byte source used 221,701 peak traced Python bytes on Windows with rules only. See [measurement limits](docs/documents.md#reproduce-the-checks).
- [x] Reopen the supported fixture outputs and inspect hidden content, metadata and extracted text for synthetic markers. Verify removal in PDFs using rendered pixels. Reject unsupported scans, images, embedded objects and layouts covered by these fixtures without publishing a partial result.
- [x] Verify a clean offline installation with prepared assets. Run all 57 file and playground tests against the installed wheel. Try the packaged playground and the custom pack recipe.
- [ ] CI passes on supported platforms, scans have reviewed outcomes, and the release inventory includes approved licenses and versions.

## 6. Approval checkpoint

The maintainer approved **Phase 1, F1–F7** with the proposed language sequence.
The maintainer approved the Phase 2 push and requested a Phase 4 start.
The [four-phase plan](#four-phase-plan) tracks Phase 4 progress. External
provider use and production deployment remain pending.
