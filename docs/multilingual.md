# Using the six experimental language packs

Select language codes separately from region codes. The library defaults to Arabic
and English. The example below uses rules for six additional languages and
Pakistan's independently configurable phone and identity formats.

```python
from cloakix import Masker

languages = ["ur", "ur-Latn", "hi", "fr", "de", "es"]
rules = Masker(languages=languages, regions=["pk"], ner=False)
assert rules.mask("Me llamo Lucía García.").text == "Me llamo <PERSON_1>."
assert rules.mask("मेरा नाम सीमा वर्मा है।").text == "मेरा नाम <PERSON_1> है।"
assert rules.mask("Mera naam Aisha Noor hai.").text == "Mera naam <PERSON_1> hai."
```

| Language | Code | Rule examples |
|---|---|---|
| Urdu | `ur` | Introductions, honorifics, hospital visits, report ownership, insurance and passport labels |
| Roman Urdu | `ur-Latn` | Variants of `mera naam` and `uska naam`, calls, visits, file and policy labels |
| Hindi | `hi` | Devanagari titles and vowel signs, report ownership, patient numbers, passports and insurance labels |
| French | `fr` | `Je m'appelle`, `Mme`, name particles, apostrophes and medical record labels |
| German | `de` | `Ich heiße`, `Herr`, `Frau`, compound surnames, patient and insurance labels |
| Spanish | `es` | `Me llamo`, `Dra.`, surname particles, multiple surnames and clinical file labels |

Selecting `ur` also enables Roman Urdu for compatibility. Select `ur-Latn` alone
to use the Latin-script rules independently. The healthcare domain supplies the
medical and insurance labels. Language selection does not choose a country or
validate a national ID. The [Pakistan guide](urdu-pakistan.md) describes regional scope.

Urdu, Hindi and Roman Urdu can also recognize two to four words at the start of
a clause as a name when a specific phrase follows. These rules work offline
without model weights. A leading word meaning “today” or “yesterday/tomorrow”
stays visible. Roman Urdu names can be lowercase.

```python
from cloakix import Masker

rules = Masker(languages=["ur", "hi"], ner=False)
assert rules.mask("آج صبا اقبال ہسپتال گئیں۔").text == "آج <PERSON_1> ہسپتال گئیں۔"
assert rules.mask("आज आदित्य जोशी आए थे।").text == "आज <PERSON_1> आए थे।"
assert rules.mask("अनन्या चौधरी की रिपोर्ट तैयार है।").text == "<PERSON_1> की रिपोर्ट तैयार है।"
assert rules.mask("Aaj nida anwar ghar par hain.").text == "Aaj <PERSON_1> ghar par hain."
```

These patterns need a cue. Standalone names, short subjects and unfamiliar
spellings can still be missed. A common noun phrase in the same position can
also be mistaken for a name.

## Add the shared model

Install the NER extra in the checkout with `pip install -e ".[ner]"`. Select
`multilingual_ner=True` for the new packs. `ner=True` on its own enables the
existing Arabic and English checkpoints when those languages are selected.
Use `ner=False` for rules-only operation and omit the shared flag.

```python
from cloakix import Masker

masker = Masker(
    languages=["ur", "hi", "fr", "de", "es"],
    regions=["pk"],
    multilingual_ner=True,
    device="cpu",
).load()
result = masker.mask("Luc Moreau a appelé.", language_hint="fr")
print(result.text)
```

The six packs share one pinned multilingual DistilBERT checkpoint, about 539 MB
of weights. Adding `ar` and `en` enables their two dedicated models too.
The shared model's published training languages include French, German and
Spanish. Hindi, Urdu and Roman Urdu rely on transfer from other languages.
The model card declares AFL-3.0. Weights download separately.
[Model card](https://huggingface.co/Davlan/distilbert-base-multilingual-cased-ner-hrl)
and [pinned configuration](../src/cloakix/ner/multilingual.py).

Cache the shared checkpoint once, then set `HF_HUB_OFFLINE=1` before starting Python.
Use the same account and cache directory for download and inference.

```sh
cloakix download-models --languages ur,hi,fr,de,es --multilingual-ner
cloakix mask --languages ur,hi,fr,de,es --multilingual-ner --language-hint fr "Luc Moreau a appelé."
```

For the API set `CLOAKIX_LANGUAGES=ur,hi,fr,de,es`, `CLOAKIX_NER=true` and
`CLOAKIX_MULTILINGUAL_NER=true`. Use an enabled code as `language_hint` on any
mask or analyze request. A batch shares one hint. English and Arabic can also
be included in the language list after caching their models.

## Routing limits

Script boundaries separate adjacent Latin, Arabic-script and Devanagari text.
The router uses common words and phrases to distinguish languages within a script.
Short names and code-switching inside a clause can be ambiguous. With English enabled,
Latin text without a recognized cue normally goes to English. An ambiguous run
between multiple other Latin languages can go to the shared model as `mul`.
When Arabic and Urdu are both enabled, the shared model can also handle ambiguous
Arabic-script names. Unsupported scripts and tokens longer than 64 characters
skip model inference. Rules inspect the full normalized text.

Informal spellings and names without introductions can be missed. Supply verified
`known` values when available and review results before sharing sensitive text.
See the [initial evaluation](../benchmarks/LANGUAGES.md) and the
[Urdu, Hindi and Roman Urdu retest](../benchmarks/SOUTH_ASIAN.md) for measured limitations.
