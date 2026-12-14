# Phase 1 CPU results

**14 December 2026 · Synthetic v1 · Experimental**

Keep the original model selection and language defaults. For an Urdu and Pakistan
pilot on CPU, enable `ur` and `pk` explicitly. The two existing models improve
Arabic and English name coverage when the deployment can accommodate about
1.2 GiB of process memory. A rules-only deployment used about 31 MiB here.
Both profiles require review before sharing sensitive text.

**No profile met the 1% document leakage target.** Expanded NER correctly identified
36 of 39 mentions and left three of 33 sensitive documents partially exposed.
The interval for that 9.1% rate is wide. The mixed-script sample is intentionally
small, includes unsupported languages and has provisional labels. It cannot
establish accuracy on hospital records or natural traffic.

## What to address next

* Expanded NER missed the Urdu label for a hospital registration number, an
  untitled Urdu name in a pickup note and a Hindi name. It also masked a word
  in an ordinary Roman Urdu opinion. The Hindi pack belongs to Phase 3.
  Use independently reviewed examples and a new holdout for the next iteration.
* Expanded NER found 12 of 14 people and two of three medical record numbers.
  Seven phone and three email examples matched exactly. These denominators are
  too small to verify the proposed category targets.
* GLiNER Multi covered one additional sensitive document compared with expanded
  NER. It changed five of nine clean controls, removed 126 of 2,077 non-sensitive
  characters (6.1%) and used about 3.4 GiB. Keep it out of the runtime.
* The default profiles showed no exact recall drop for Arabic or English in
  this sample. The larger multilingual gain includes additional regional
  formats. Do not attribute that entire gain to language routing.

## Exact detection

Both type and original offsets must match. Only the first numeric column uses the
development split. Linked JSON includes per-language and per-entity metrics,
language macro averages, hardware, versions and timing details. The full task
includes unsupported entities. The common-label column uses PERSON only.

| Profile | Dev TP / 40 | Holdout TP / 39 | FP | Precision | Recall | Micro F1 | PERSON F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Reference rules | [23](results/dev-rules.json) | [22](results/holdout-rules.json) | 5 | 81.5% | 56.4% | 0.667 | 0.545 |
| Reference NER | [24](results/dev-ner.json) | [27](results/holdout-ner.json) | 7 | 79.4% | 69.2% | 0.740 | 0.741 |
| Default rules | [25](results/dev-default.json) | [24](results/holdout-default.json) | 4 | 85.7% | 61.5% | 0.716 | 0.636 |
| Default NER | [25](results/dev-default-ner.json) | [28](results/holdout-default-ner.json) | 7 | 80.0% | 71.8% | 0.757 | 0.741 |
| Expanded rules | [39](results/dev-expanded.json) | [34](results/holdout-expanded.json) | 1 | 97.1% | 87.2% | 0.919 | 0.800 |
| Expanded NER | [39](results/dev-expanded-ner.json) | [36](results/holdout-expanded-ner.json) | 1 | 97.3% | 92.3% | 0.947 | 0.889 |
| Presidio EN | [12](results/dev-presidio.json) | [13](results/holdout-presidio.json) | 19 | 40.6% | 33.3% | 0.366 | 0.480 |
| GLiNER PII | [15](results/dev-gliner.json) | [14](results/holdout-gliner.json) | 13 | 51.9% | 35.9% | 0.424 | 0.148 |
| Expanded + Multi | [33](results/dev-multi.json) | [29](results/holdout-multi.json) | 17 | 63.0% | 74.4% | 0.682 | 0.343 |

## Redaction and over-masking

The first five measures use full redaction. The last column separately applies
the partial masking operator, which intentionally exposes characters.
A wrong type can cover a whole value while failing the exact detection test.

| Profile | Leaks / 39 mentions | Leaks / 33 documents | Document rate (95% CI) | Changed clean / 9 | Extra chars / 2,077 | Partial leaks / 33 docs |
|---|---:|---:|---:|---:|---:|---:|
| Reference rules | 14 | 13 | 39.4% (24.7%–56.3%) | 1 | 5 | 25 |
| Reference NER | 9 | 9 | 27.3% (15.1%–44.2%) | 1 | 13 | 21 |
| Default rules | 12 | 11 | 33.3% (19.8%–50.4%) | 1 | 5 | 24 |
| Default NER | 8 | 8 | 24.2% (12.8%–41.0%) | 1 | 13 | 21 |
| Expanded rules | 5 | 5 | 15.2% (6.7%–30.9%) | 1 | 5 | 20 |
| Expanded NER | 3 | 3 | 9.1% (3.1%–23.6%) | 1 | 5 | 18 |
| Presidio EN | 21 | 19 | 57.6% (40.8%–72.8%) | 5 | 79 | 23 |
| GLiNER PII | 18 | 17 | 51.5% (35.2%–67.5%) | 2 | 74 | 25 |
| Expanded + Multi | 2 | 2 | 6.1% (1.7%–19.6%) | 5 | 126 | 17 |

## Exact matches by language

Each cell is correct mentions divided by labeled mentions. A matched structured
number in an unsupported language does not establish name detection.
Presidio used English only. Urdu uses rules, and the original models
cover Arabic and English. The [protocol and licensing notes](README.md)
identify other exclusions, tokenizer versions and the spaCy compatibility warning.

| Profile | Arabic | English | Urdu | Roman Urdu | Urdu–EN | AR–Urdu | AR–EN | Hindi |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Reference rules | 6/7 | 11/14 | 0/7 | 1/2 | 0/3 | 2/2 | 2/2 | 0/2 |
| Reference NER | 7/7 | 13/14 | 0/7 | 1/2 | 2/3 | 2/2 | 2/2 | 0/2 |
| Default rules | 6/7 | 12/14 | 0/7 | 1/2 | 0/3 | 2/2 | 2/2 | 1/2 |
| Default NER | 7/7 | 13/14 | 0/7 | 1/2 | 2/3 | 2/2 | 2/2 | 1/2 |
| Expanded rules | 6/7 | 13/14 | 6/7 | 2/2 | 2/3 | 2/2 | 2/2 | 1/2 |
| Expanded NER | 7/7 | 14/14 | 6/7 | 2/2 | 2/3 | 2/2 | 2/2 | 1/2 |
| Presidio EN | 0/7 | 9/14 | 0/7 | 1/2 | 1/3 | 0/2 | 2/2 | 0/2 |
| GLiNER PII | 1/7 | 9/14 | 0/7 | 1/2 | 2/3 | 0/2 | 1/2 | 0/2 |
| Expanded + Multi | 6/7 | 10/14 | 5/7 | 2/2 | 3/3 | 1/2 | 1/2 | 1/2 |

## CPU measurements

The held-out run processed 42 records per pass, one request at a time, using
two CPU threads and three timed passes per process. The sample has short strings
and a long-input stress case. Results depend on processor load and tokenization.

| Profile | Cold s | p50 ms | p95 ms | Repeat p95 ms | p99 ms | Docs/s | Peak MiB | Repeat MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Reference rules | 0.02 | 0.158 | 0.347 | 0.334 | 2.900 | 4242.7 | 30.3 | 30.5 |
| Reference NER | 12.79 | 58.110 | 161.752 | 210.921 | 588.838 | 12.7 | 1169.8 | 1170.3 |
| Default rules | 0.03 | 0.170 | 0.390 | 0.416 | 2.813 | 3851.0 | 30.4 | 30.6 |
| Default NER | 11.47 | 45.520 | 143.934 | 103.947 | 507.356 | 17.8 | 1171.8 | 1171.8 |
| Expanded rules | 0.03 | 0.198 | 0.446 | 1.028 | 3.489 | 3279.3 | 30.6 | 30.5 |
| Expanded NER | 11.97 | 45.016 | 98.607 | 91.352 | 1114.648 | 16.1 | 1166.3 | 1166.0 |
| Presidio EN | 13.50 | 4.090 | 24.257 | 19.981 | 69.005 | 140.6 | 414.3 | 415.1 |
| GLiNER PII | 13.65 | 165.306 | 234.959 | 314.164 | 801.169 | 5.5 | 1718.3 | 1714.4 |
| Expanded + Multi | 20.42 | 254.018 | 404.088 | 373.373 | 1518.329 | 3.4 | 3471.1 | 3472.7 |

All nine profiles reproduced the same detection and leakage counts, per-language
and per-entity scores, and source and dataset fingerprints in a second offline run.
The [timing records](results/reproduction.json) retain both sets of measurements.
These are repeated measurements of the same examples, without a second tuning pass.

Default rules p95 rose by 12.4% on the first run and 24.6% on the repeat relative
to reference rules. Both exceed the proposed 10% regression budget, even though
the absolute differences were below 0.1 ms. The expanded rules p95 also varied
substantially between runs. Repeat performance testing on a dedicated host
with a larger fixed workload before making throughput commitments.
