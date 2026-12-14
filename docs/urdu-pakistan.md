# Urdu and Pakistan pilot

Both packs are opt-in and experimental. The default language and country selections
are unchanged. Add `ur` for Urdu cues, `pk` for Pakistani formats, or both.

```python
from cloakix import Masker

masker = Masker(languages=["ar", "en", "ur"], regions=["gcc", "eg", "pk"], ner=False)
result = masker.mask("میرا نام علی خان ہے۔ موبائل 0300 1234567", language_hint="ur")
assert result.text == "میرا نام <PERSON_1> ہے۔ موبائل <PHONE_1>"
```

```sh
cloakix mask --no-ner --languages en,ur --regions pk --language-hint ur "میرا نام علی ہے۔"
```

For the API set `CLOAKIX_LANGUAGES=ar,en,ur` and `CLOAKIX_REGIONS=gcc,eg,pk`.
The optional `language_hint` field is accepted by mask, analyze and batch and must
name an enabled pack. A batch shares a single hint. Detection and masking always
use original Python character offsets with exclusive ends.

## What the hint changes

Rules search the whole normalized message. Optional models and custom recognizers
receive script runs. When both Arabic and Urdu are enabled, script-specific letters
and common words guide routing. The hint breaks ties. An ambiguous Arabic-script
name can use the optional shared model or receive `und` when it is disabled.
Roman Urdu phrases and Urdu hints can route Latin text to `ur-Latn`.

The `ur` pack includes Roman Urdu. Select `ur-Latn` on its own to process only
the Latin-script variant. Both support name cues and healthcare labels. Set
`multilingual_ner=True` to add the [shared model](multilingual.md). The model's
published training languages omit Urdu and Roman Urdu. Check uncued names and
spelling variants, and supply verified `known` values when available.

## What the Pakistan rules recognize

* CNIC and NICOP use 13 digits. A compact value needs an adjacent label.
  The distinctive five-seven-one dashed form also works alone. A match says
  nothing about issuance or validity. No identity checksum is assumed.
  [FBR registration guide](https://iris.fbr.gov.pk/templates/IRIS_Registration_2.0_User_Manual.pdf#page=4)
  and [PASTIC form](https://www.pastic.gov.pk/scientist/signup.aspx).
* The phone rules cover mobiles in the published 30–36 range and a fixed-line
  subset for Karachi and Lahore. Local trunk, +92 and 0092 forms are covered.
  Other plus-prefixed numbers may still match the generic international detector.
  [PTA plan published by ITU](https://www.itu.int/dms_pub/itu-t/opb/sp/T-SP-OB.1233-2021-OAS-PDF-E.pdf#page=6).
* Ten cities have English and Urdu spellings. Latin spellings are case-sensitive.
  [Pakistan Bureau of Statistics census](https://www.pbs.gov.pk/wp-content/uploads/2020/07/National-Census-Report-2023-2.pdf#page=134).
* The existing IBAN validator checks PK length and MOD 97. The existing passport
  rule accepts labeled two-letter, seven-digit examples, alongside other countries'
  broader formats. [State Bank guidance](https://www.sbp.org.pk/circulars/psd-circular-no-02-of-2012)
  and [PASTIC form](https://www.pastic.gov.pk/scientist/signup.aspx).
* A seven-digit NTN with a label maps to `REFERENCE_NUMBER`. An individual’s
  13-digit CNIC after NTN maps to `NATIONAL_ID`. [FBR guidance](https://www.fbr.gov.pk/categ/active-taxpayer-list-income-tax/51148/30846/71148).
* Five-digit postal codes use the shared contextual `ADDRESS` rule and English or
  Urdu labels. This checks the format only. [Pakistan Post directory](https://pakpost.gov.pk/postcodes.php).

The catch-all number rule may still mask long unlabeled or malformed values as
`ID_NUMBER`. See [format and ambiguity tests](../tests/test_urdu_pakistan.py).
