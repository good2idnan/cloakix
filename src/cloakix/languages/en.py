"""English language pack."""

from __future__ import annotations

from cloakix.ner.spec import NerModelSpec
from cloakix.packs import LanguagePack
from cloakix.recognizers.base import Recognizer
from cloakix.recognizers.names import EnglishTitleNameRecognizer

CONTEXT = {
    "PHONE": [
        "phone",
        "phone no",
        "mobile",
        "mobile no",
        "mob",
        "cell",
        "cellphone",
        "tel",
        "telephone",
        "call",
        "call me",
        "contact",
        "contact no",
        "whatsapp",
        "my number",
        "fax",
    ],
    "NATIONAL_ID": [
        "national id",
        "id no",
        "id number",
        "id#",
        "identity",
        "iqama",
        "emirates id",
        "eid",
        "qid",
        "qatar id",
        "civil id",
        "civil no",
        "civil number",
        "cpr",
        "national number",
        "nid",
        "residence permit",
        "resident id",
    ],
    "PASSPORT": ["passport", "passport no", "passport number"],
    "CREDIT_CARD": ["card", "credit card", "debit card", "visa", "mastercard", "mada"],
    "BANK_ACCOUNT": ["account", "account no", "account number", "acct", "a/c", "bank account"],
    "REFERENCE": [
        "appointment",
        "booking",
        "reservation",
        "invoice",
        "receipt",
        "claim",
        "ticket",
        "order",
        "case",
        "request",
        "reference",
        "ref",
        "complaint",
        "transaction",
    ],
    "ADDRESS": ["postal code", "post code", "zip", "zip code", "national address"],
}

TITLES = [
    "dr",
    "doctor",
    "mr",
    "mrs",
    "ms",
    "miss",
    "mx",
    "prof",
    "professor",
    "nurse",
    "sister",
    "patient",
    "sir",
    "madam",
    "eng",
    "engineer",
    "capt",
    "captain",
    "sheikh",
    "my son",
    "my daughter",
    "my wife",
    "my husband",
    "my father",
    "my mother",
    "my brother",
    "my sister",
]
STRONG_TITLES = ["my name is", "name is", "name:", "named"]

# Titles after which a lowercase or Arabizi name is accepted ("thanks dr ahmed",
# "dr 5aled"). Kept to words that are almost always followed by a name.
LOWERCASE_TITLES = [
    "dr",
    "doctor",
    "nurse",
    "mr",
    "mrs",
    "ms",
    "miss",
    "prof",
    "professor",
    "eng",
    "sheikh",
    "capt",
    "captain",
    "my son",
    "my daughter",
    "my wife",
    "my husband",
    "my father",
    "my mother",
    "my brother",
    "my sister",
    "my name is",
    "name:",
]

# Words that end a lowercase name: function words, common verbs and adjectives, and hospital
# nouns that follow "doctor" or "nurse" ("the nurse station", "my doctor appointment").
NAME_STOPWORDS = """
a an the and or but so then than if as at by for from in into of on off onto to with without
about after before during until while is am are was were be been being has have had do does
did not no never very too also just really quite always still again only even who whom whose
which what when where why how that this these those there here he she they we i me my our
your his her their it its him them us you said says told tells gave gives came come comes
went go goes saw sees see checked check treated treats helped helps explained explains asked
asks called calls examined examines arrived left ignored refused kept took takes made makes
wrote prescribed gave was's will would can could should may might must let lets please thanks
thank great good bad nice kind rude excellent amazing helpful friendly professional best worst
late early busy available assigned new old other another every each all any some one two
office clinic room station desk team staff appointment appointments visit visits department
ward call shift care practitioner assistant aide report reports note notes record records
today yesterday tomorrow tonight morning evening night week month year
""".split()

NER_MODEL = NerModelSpec(
    language="en",
    model_id="dslim/bert-base-NER",
    revision="d1a3e8f13f8c3566299d95fcfc9a8d2382a9affc",
    label_map={"PER": "PERSON", "LOC": "LOCATION", "ORG": "ORGANIZATION"},
    size_mb=433,
    license="MIT",
)


# Words the NER model sometimes tags as a person or place on their own
# ("waited in the ER", "Emirates ID", "Iqama 2012345670"). Titles are included so a lone
# "Dr" is never masked; the name after it still is.
NER_IGNORE = [
    *TITLES,
    "ER",
    "ICU",
    "NICU",
    "PICU",
    "CCU",
    "OPD",
    "OR",
    "ENT",
    "MRI",
    "CT",
    "ECG",
    "EKG",
    "IV",
    "ID",
    "IDs",
    "Iqama",
    "Emirates",
    "Emirati",
    "Hospital",
    "Clinic",
    "Pharmacy",
    "Reception",
    "Emergency",
    "Ward",
    "Lab",
    "Radiology",
    "Insurance",
    "COVID",
    "Covid",
    "WhatsApp",
    "Gmail",
    "Hotmail",
    "Outlook",
    "Absher",
    "Tawakkalna",
    "Sehhaty",
]


def _recognizers() -> list[Recognizer]:
    return [
        EnglishTitleNameRecognizer(
            TITLES, STRONG_TITLES, stopwords=NAME_STOPWORDS, lowercase_titles=LOWERCASE_TITLES
        )
    ]


PACK = LanguagePack(
    code="en",
    name="English",
    context=CONTEXT,
    recognizers=_recognizers,
    ner_model=NER_MODEL,
    ner_ignore=NER_IGNORE,
)
