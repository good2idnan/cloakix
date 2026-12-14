# Urdu, Hindi and Roman Urdu follow-up

14 December 2026

## What changed

The [subject rules](../src/cloakix/recognizers/introductions.py) recognize
two to four words in a clause before a limited set of cues, such as a hospital
visit, a phone call or ownership of a report. They use the original language's
word boundaries and reject common clinical terms, quantities, pronouns and titles.
No rule depends on a test person's name.

The Roman Urdu pack also recognizes lowercase subjects and joined possessives
such as `uska naam`. More routing cues distinguish requests, phone labels and
verb phrases from English. The [shared model](../src/cloakix/ner/multilingual.py)
excludes contextual labels and time prefixes from predicted names. When a
subject rule and the shared model identify exactly the same characters as a
person and a location respectively, the active subject rule wins. The conflict
rule preserves wider model spans and honors score and entity filters.

[Regression tests](../tests/test_subject_names.py) cover the three reported
leaks, ordinary phrases, original offsets, model predictions, known values and
batch order. The model weights and default languages are unchanged.

## Results

Each pair below shows the original and revised counts. Exact matches require the
correct type and both boundaries. FP counts predictions without an exact match.
A leak means any part of the annotated value was left visible. Each sensitive
document contains one annotated value. Clean changes count documents without
annotated values that the detector modified. Links lead to raw run records.

### Original held-out examples

| Profile | Exact / 54 | FP | Leaks / 54 | Clean changed / 18 | Runs |
|---|---:|---:|---:|---:|---|
| Rules | 36 → 42 | 0 → 0 | 18 → 12 | 0 → 0 | [Before](results/languages-v1/holdout-rules.json) · [After](results/south-asian/after/holdout-rules.json) |
| Rules + shared model | 50 → 54 | 6 → 0 | 3 → 0 | 0 → 0 | [Before](results/languages-v1/holdout-shared.json) · [After](results/south-asian/after/holdout-shared.json) |
| All eight packs and three models | 50 → 54 | 7 → 0 | 3 → 0 | 1 → 0 | [Before](results/languages-v1/holdout-all.json) · [After](results/south-asian/after/holdout-all.json) |

### Additional South Asian examples

| Profile | Exact / 24 | FP | Leaks / 24 | Clean changed / 12 | Runs |
|---|---:|---:|---:|---:|---|
| Rules | 3 → 24 | 0 → 0 | 21 → 0 | 0 → 0 | [Before](results/south-asian/before/followup-rules.json) · [After](results/south-asian/after/followup-rules.json) |
| Rules + shared model | 10 → 24 | 8 → 0 | 12 → 0 | 0 → 0 | [Before](results/south-asian/before/followup-shared.json) · [After](results/south-asian/after/followup-shared.json) |
| All eight packs and three models | 10 → 24 | 10 → 0 | 11 → 0 | 2 → 0 | [Before](results/south-asian/before/followup-all.json) · [After](results/south-asian/after/followup-all.json) |

### Original development examples

| Profile | Exact / 54 | FP | Leaks / 54 | Clean changed / 18 | Runs |
|---|---:|---:|---:|---:|---|
| Rules | 38 → 42 | 0 → 0 | 16 → 12 | 0 → 0 | [Before](results/languages-v1/dev-rules.json) · [After](results/south-asian/after/dev-rules.json) |
| Rules + shared model | 53 → 53 | 0 → 0 | 1 → 1 | 0 → 0 | [Before](results/languages-v1/dev-shared.json) · [After](results/south-asian/after/dev-shared.json) |
| All eight packs and three models | 53 → 53 | 0 → 0 | 1 → 1 | 0 → 0 | [Before](results/languages-v1/dev-all.json) · [After](results/south-asian/after/dev-all.json) |

## How to interpret these results

The initial evaluation exposed an entire Urdu name and the given names of
two Hindi patients. All three now have the full name hidden, even with the
model disabled. Roman Urdu previously included a time word in one name,
masked an insurance label and, with English enabled, changed a clean instruction.
Both model configurations now preserve these words and mask the intended values.

In the additional set, the shared profile originally exposed four of eight
Urdu names, five of eight Hindi names and three of eight Roman Urdu names.
The revised detector covered all 24. The remaining development miss is a
standalone Hindi name without a title or sentence context. For known values,
supply the name explicitly using `known={"PERSON": [...]}`. Review unexpected
outputs before sharing text.

These tests use hand-written synthetic examples. The original held-out split
was inspected to reproduce the failures. We wrote the
[additional examples](datasets/languages-v1/followup.jsonl) and measured the
old detector before editing the rules. The new examples cover variants of the
same scenarios and informed adjustments to routing and type conflicts. Both
sets now serve as regression tests. Estimating real-world recall still requires
unseen data and independent fluent review. No model was trained.

## Reproduce

Follow the [offline environment instructions](README.md) and run the following
from the repository root in separate processes.

```sh
python -m benchmarks.languages rules --split followup --output .venv/followup-rules.json
python -m benchmarks.languages shared --split followup --output .venv/followup-shared.json
python -m benchmarks.languages all --split followup --output .venv/followup-all.json
```

Repeat with `--split holdout` and `--split dev` using distinct output filenames.
The [manifest](datasets/languages-v1/manifest.json) records the three SHA-256
digests. The original two input files and earlier measurements remain unchanged.
Each revised profile uses the same pinned models, where enabled, as the
[initial comparison](LANGUAGES.md) and checks for identical predictions on
three CPU passes. The current checkout reproduces the revised results.
