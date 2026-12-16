# Arabic names in hospital feedback

This check measures Arabic person-name detection on short, colloquial patient comments.
It was written for the 0.2.0 fix of the Arabic title rule, after a project masking
hospital feedback found that the rule took verbs, adverbs and nouns after a title as names.

The [dataset](datasets/names-ar-v1/cases.jsonl) holds 146 synthetic sentences with 79
labeled names: Gulf, Egyptian, Levantine and Maghreb wording, relatives, staff, sign-offs,
hospital names, public figures and Latin names inside Arabic text. 73 sentences contain no
person name, most of them a title or relative followed by an ordinary word. No real patient
text or staff names are used.
The maintainers wrote these sentences while making the fix, so the numbers show what changed.
They do not measure accuracy on unseen data.

```sh
python -m benchmarks.names_ar --rules   # rules only
python -m benchmarks.names_ar           # rules and NER models
```

The masker runs as the reporting project did: `keep=["LOCATION", "ORGANIZATION"]`.
A prediction is right when it lies inside a labeled name. A name is hidden when all its
letters are masked in the output. *Wrong masks* are words or organization parts masked as a
person. "Before" is commit `b3c0a92` (0.1.7 and later changes); "after" is 0.2.0.

## Title rule (`person_title_ar`)

| | Predicted | Right | Wrong | Precision | Names found | Recall |
|---|---:|---:|---:|---:|---:|---:|
| Before | 84 | 52 | 32 | 0.62 | 52 | 0.66 |
| After | 68 | 68 | 0 | 1.00 | 65 | 0.82 |

## Output

| Setup | Version | Names hidden | Missed | Wrong masks |
|---|---|---:|---:|---:|
| Rules only | Before | 52 / 79 | 27 | 32 |
| Rules only | After | 65 / 79 | 14 | 0 |
| Rules and NER | Before | 74 / 79 | 5 | 33 |
| Rules and NER | After | 77 / 79 | 2 | 1 |

With the models, the Arabic model (`ner_ar`) predicted 75 spans after the fix, 74 right
(0.99 precision, 0.84 recall), against 79 and 74 before. The English model now finds
lower-case Latin names inside Arabic text: 3 of 3 such names, against 1 before.

## What remains

- Rules only lose four rare names that the old rule took: `نزيه`, `يقين`, `مهيار`, `تولين`.
  They are not in the name list and start like a verb (`ن`, `ي`) or a participle (`م`), or
  end like a plural (`ين`). With the models only `يقين` ("certainty") is still missed.
- The Arabic model joins `خالد وسارة` into one span. Both names are masked, as one tag.
- A name with no title or cue (`تواصلت مع هالة`) needs the models.

The test `test_benchmark_title_rule_precision` keeps title-rule precision at 0.8 or more and
recall at 0.75 or more on this set. Results: [rules](results/names-ar-rules.json),
[rules and NER](results/names-ar-models.json). The multilingual benchmarks (`v1` and
`languages-v1`) give the same accuracy before and after the change.
