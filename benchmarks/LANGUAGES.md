# Six-language CPU pilot

14 December 2026

**Follow-up.** This report preserves the initial comparison. The
[Urdu, Hindi and Roman Urdu retest](SOUTH_ASIAN.md) covers the subsequent fixes.
The revised rules and shared model matched all 54 original held-out values.
These examples now serve as regression cases.

**Decision.** Offer a single optional DistilBERT model alongside the rules.
On held-out synthetic data the combined detector left part or all of a name
visible in 3 of 54 sensitive documents. Rules alone left 18 exposed. The
remaining errors warrant review before anyone relies on automatic masking
of sensitive documents. Arabic and English remain the defaults.

## Held-out results

We chose the shared model using the development split and then ran these
three configurations on 72 separate examples. Each split contains 54 sensitive
and 18 clean documents. An exact match requires both boundaries and the type
to match. A false positive (FP) is an unmatched prediction, including a
boundary or type error. A leak means any part of an annotated value remains
visible after redaction. A span can fail exact matching and still hide the value.

| Profile | Exact / 54 | FP | Leaking / 54 | Clean changed / 18 | p50 ms | p95 ms | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Rules only](results/languages-v1/holdout-rules.json) | 36 | 0 | 18 | 0 | 0.08 | 0.13 | 33.6 |
| [Rules + DistilBERT](results/languages-v1/holdout-shared.json) | 50 | 6 | 3 | 0 | 18.12 | 27.77 | 1017.6 |
| [Rules + DistilBERT + Arabic and English](results/languages-v1/holdout-all.json) | 50 | 7 | 3 | 1 | 23.96 | 49.74 | 1862.2 |

The shared model and rules matched 32 of 36 names and all 18 other values
exactly. Five of the six unmatched predictions were person spans and one was
a location. All occurred in sensitive documents. The combined detector also
hid 23 characters outside the labels. Its observed document leakage was 5.6%
(95% Wilson interval 1.9–15.1%), compared with 33.3% (22.2–46.6%) for rules.
These intervals describe uncertainty on a small synthetic sample. They cannot
predict performance on a particular customer dataset.

### Held-out results by language

Each cell shows **exact matches / false positives / documents with leaks**.
Each language has nine sensitive documents and three clean controls.

| Language | Rules | Rules + shared | All eight languages enabled |
|---|---:|---:|---:|
| Urdu | 6 / 0 / 3 | 8 / 2 / 1 | 8 / 2 / 1 |
| Roman Urdu | 6 / 0 / 3 | 8 / 2 / 0 | 8 / 3 / 0 |
| Hindi | 6 / 0 / 3 | 7 / 2 / 2 | 7 / 2 / 2 |
| French | 6 / 0 / 3 | 9 / 0 / 0 | 9 / 0 / 0 |
| German | 6 / 0 / 3 | 9 / 0 / 0 | 9 / 0 / 0 |
| Spanish | 6 / 0 / 3 | 9 / 0 / 0 | 9 / 0 / 0 |

Hindi and Urdu account for the three leaks. Roman Urdu had one inexact
match that still hid the full value. Enabling Arabic and English added a
false positive on a clean Roman Urdu example. Nine positive examples per
language are too few to establish production readiness, even for the three
languages with no observed errors. Prioritize more independently reviewed
names without titles, spelling variants and mixed English sentences. Keep
this split frozen and use fresh data to assess follow-up changes.

## Development comparison

| Profile | Exact / 54 | FP | Leaking / 54 | Clean changed / 18 | p50 ms | p95 ms | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Rules only](results/languages-v1/dev-rules.json) | 38 | 0 | 16 | 0 | 0.10 | 0.18 | 34.1 |
| [Rules + DistilBERT](results/languages-v1/dev-shared.json) | 53 | 0 | 1 | 0 | 31.84 | 143.48 | 1013.7 |
| [Rules + DistilBERT + Arabic and English](results/languages-v1/dev-all.json) | 53 | 0 | 1 | 0 | 37.57 | 208.95 | 1861.2 |
| [Rules + WikiANN XLM-R](results/languages-v1/dev-wikiann.json) | 53 | 5 | 0 | 1 | 53.19 | 130.68 | 1778.2 |
| [Rules + mDeBERTa](results/languages-v1/dev-deberta.json) | 50 | 0 | 4 | 0 | 1376.59 | 1645.16 | 1098.8 |
| [Rules + GLiNER](results/languages-v1/dev-gliner.json) | 43 | 14 | 3 | 6 | 186.45 | 300.61 | 3470.9 |

Both DistilBERT and WikiANN XLM-R matched 53 values exactly. WikiANN XLM-R
covered the remaining value, while DistilBERT missed a standalone Hindi
name. We chose DistilBERT for the opt-in pilot because it produced fewer
incorrect predictions, used less memory and has explicit model license
metadata. Revisit the decision if new reviewed data favors another model.
These runs use different benchmarks from the [original pilot](REPORT.md).

## What changed

The new [language packs](../docs/multilingual.md) share a single optional checkpoint.
The existing Arabic and English models run on their own routed text when enabled.
The benchmark uses whole documents with automatic routing, full redaction,
the healthcare domain and GCC, Egypt and Pakistan regions. The six-pack profile
includes `ur`, `ur-Latn`, `hi`, `fr`, `de` and `es`. The eight-pack profile also
enables Arabic and English on the same six-language inputs to check routing.

## Model selection

* [Multilingual DistilBERT](https://huggingface.co/Davlan/distilbert-base-multilingual-cased-ner-hrl)
  matched 53 of 54 development values with zero extra detections. Its card
  lists French, German and Spanish among ten fine-tuning languages and declares
  AFL-3.0. Treat Urdu, Roman Urdu and Hindi as cross-language transfer experiments.
  The weights are a separate opt-in download. See [NOTICE](../NOTICE).
* [WikiANN XLM-R](https://huggingface.co/Davlan/xlm-roberta-base-wikiann-ner)
  lists Urdu, Hindi, French and Spanish. It covered every development value but
  produced five extra or incorrectly typed spans. The checkpoint has no clear
  model license in its card metadata. Kept for evaluation only.
* [Multilingual mDeBERTa](https://huggingface.co/Rishabh157/unified-multilingual-ner-mdeberta)
  lists Hindi and the three European languages and declares MIT. We mapped
  its person subclasses and settlement labels to Cloakix categories. Four
  development mentions leaked, and CPU latency was higher in this environment.
* [GLiNER Multi v2.1](https://huggingface.co/urchade/gliner_multi-v2.1)
  used the original two prompts and a 0.50 threshold. It changed six of 18 clean
  controls. Conversion emitted tokenizer warnings concerning byte fallback,
  regex configuration and length limits. These results apply to that adapter.
  The card declares Apache-2.0.

Model-card metadata is recorded separately from training-data rights. Distribution
review is still open. The [adapter](languages.py) pins the revisions and label maps.
The following SHA-256 digests identify the actual safetensors weights. GLiNER and
its tokenizer are recorded in the earlier [snapshot inventory](artifacts.json).

| Model | SHA-256 |
|---|---|
| DistilBERT | `c702d2d069b66236f57552155c90b50b0b89a7762190b423ded3910ef953ac29` |
| XLM-R | `2a0ab1c7a353a8f489fb08eeb7fbd0b9f060bbcc8d5fa4a25d8326df35dba711` |
| mDeBERTa | `b60ebc17fde229e61acb0c54237cb86b163a3386215d8323f74df5d727e21941` |

## How the rules were chosen

These cues are engineering heuristics. They recognize plausible labels and spans.
They do not establish issuance or validity of a document.

| Language | Evidence and implementation |
|---|---|
| Urdu | Hospital registration cues extend the previous medical record rules. [Example form](https://peshawarhcmb.gov.pk/case_files/2020/2020_07_18/200718092217am5670.pdf#page=61) |
| Roman Urdu | Variable spellings and English mixing motivate separate routing, explicit hints, variants of introductions and bounded subject patterns. [ACL Anthology study](https://aclanthology.org/2025.lowresnlp-1.9/) |
| Hindi | Preserve combining marks in names and use registration cues near normalized digits. [Unicode segmentation](https://www.unicode.org/reports/tr29/) and [Uttar Pradesh outpatient procedure](https://nhm.up.gov.in/assets/site-files/quality_assurance/OPD_Hindi.pdf#page=3) |
| French | Recognize accented names and record labels. Administrative file numbers may differ from permanent patient identifiers. [AP-HP terminology](https://panorama.eds.aphp.fr/explorer-les-donnees/d4e20972-b773-46d2-979e-be666101ee70/overview) |
| German | Support particles in surnames and insurance labels such as KVNR. [gematik glossary](https://fachportal.gematik.de/fileadmin/Fachportal/Glossar/gemGlossar_V5.2.0.pdf#page=22) |
| Spanish | Preserve compound surnames and recognize medical history labels. [Spanish Ministry of Health](https://dana.sanidad.gob.es/organizacion/sns/planCalidadSNS/docs/PT.pdf#page=144) |

The Latin-script rules preserve internal particles, multiple surname components,
apostrophes, hyphens and decomposed accents. [W3C personal names](https://www.w3.org/International/questions/qa-personal-names)
and [Unicode CLDR person names](https://www.unicode.org/reports/tr35/tr35-personNames.html)
inform the example design.

## Reproduce

Both original [synthetic splits](datasets/languages-v1/manifest.json) have 12 records per
language, including three clean controls. Each sensitive document has one
annotation. The split checks cover file hashes and disjoint full annotated values.
Scenarios overlap between splits, so the test measures variation within these
scenarios. Independent fluent annotation review is pending. No training took place.

Provision the pinned models locally first. Use the [benchmark environment](README.md)
including the separate GLiNER environment for `gliner`. From the repository root run

```sh
python -m benchmarks.languages rules --split holdout --output .venv/holdout-rules.json
python -m benchmarks.languages shared --split holdout --output .venv/holdout-shared.json
python -m benchmarks.languages all --split holdout --output .venv/holdout-all.json
```

For development choose `--split dev` and a profile from `rules`, `shared`, `all`,
`wikiann`, `deberta` or `gliner`. The three screening alternatives run once.
The three primary profiles run three passes each, with an equality check for every
prediction. All runs use one warm-up and two CPU threads on a Core Ultra 7 155H
under Windows. Some development runs overlapped other local work. Timing figures
are indicative and depend on the software environment. The per-run JSON includes
source and dataset hashes, package versions, precision, recall, false negatives,
leakage, masking of extra characters and peak working set. The original
[metric definitions](README.md#measurement-definitions) apply.
