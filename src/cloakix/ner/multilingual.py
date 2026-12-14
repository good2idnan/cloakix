"""One optional checkpoint shared by the experimental language packs."""

import re

from cloakix.ner.spec import NerModelSpec

LANGUAGES = frozenset({"ur", "ur-Latn", "hi", "fr", "de", "es"})

# Remove only contextual label prefixes. A standalone "Bima" or "Kal" may
# genuinely be a name. Use the routed clause, never a global ignore list.
LABEL_PREFIXES = {
    "ur": re.compile(r"(?<!\w)(?:مریضہ?(?=[ \t]+کا[ \t]+نام)|بیمہ[ \t]+(?:نمبر|کارڈ))(?!\w)"),
    "ur-Latn": re.compile(
        r"\b(?:(?:beema|bima)[ \t]+number|na?am[ \t]+likh(?:en|ein)"
        r"|raa?bt(?:ay|e)[ \t]+ke[ \t]+liye"
        r"|^(?:aaj|kal)(?=(?:[ \t]+[a-z'’-]{2,40}){2,4}[ \t]+"
        r"(?:ghar|hospital|aspatal|aaye|aayi|ne|ki|se|ko)\b))\b",
        re.I,
    ),
}

MODEL = NerModelSpec(
    language="mul",
    model_id="Davlan/distilbert-base-multilingual-cased-ner-hrl",
    revision="d421f57d5b1d36b375408588669e9340f9b11a89",
    label_map={"PER": "PERSON", "LOC": "LOCATION", "ORG": "ORGANIZATION"},
    size_mb=539,
    license="AFL-3.0",
)

# A standalone honorific can itself be mislabeled as a person.
TITLES = frozenset(
    [
        "dr",
        "dra",
        "dre",
        "doctor",
        "docteur",
        "docteure",
        "doctora",
        "doktor",
        "monsieur",
        "madame",
        "mme",
        "mlle",
        "herr",
        "frau",
        "sr",
        "sra",
        "señor",
        "señora",
        "ڈاکٹر",
        "جناب",
        "محترمہ",
        "श्री",
        "श्रीमती",
        "सुश्री",
        "डॉ",
        "डॉक्टर",
    ]
)
