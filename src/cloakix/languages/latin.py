"""French, German and Spanish name cues and context terms."""

from __future__ import annotations

import re

from cloakix.languages.en import FORM_WORDS
from cloakix.packs import LanguagePack
from cloakix.recognizers.base import AnalysisInput, Detection, Recognizer

_TOKEN = re.compile(r"[A-Za-zÀ-ÖØ-öø-ɏḀ-ỿ][A-Za-zÀ-ÖØ-öø-ɏḀ-ỿ\u0300-\u036f'’\-]*")
_SPACE = re.compile(r"[ \t]+")


class LatinNameRecognizer(Recognizer):
    """Recognize capitalized names and preserve internal surname particles."""

    def __init__(self, code: str, cues: str, particles: str, stopwords: str) -> None:
        self.name = f"{code}_introduction"
        self.cue = re.compile(rf"(?<!\w)(?:{cues})(?:[.]?[ \t]*[:：][ \t]*|[.]?[ \t]+)", re.I)
        self.particles = frozenset(particles.split())
        # These rules also see English forms, where "Patient" is the same word: "Patient ID".
        self.stopwords = frozenset([*stopwords.split(), *FORM_WORDS])

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        result = []
        for match in self.cue.finditer(data.text):
            start = pos = end = match.end()
            for _ in range(6):
                word = _TOKEN.match(data.text, pos)
                if not word:
                    break
                token = word.group()
                particle = pos > start and token in self.particles
                if not particle:
                    if (
                        token.casefold() in self.stopwords
                        or not token[0].isupper()
                        or len(token) < 2
                    ):
                        break
                    end = word.end()
                space = _SPACE.match(data.text, word.end())
                if not space:
                    break
                pos = space.end()
            if end > start:
                result.append(Detection("PERSON", start, end, 0.8, self.name))
        return result


FR = LanguagePack(
    code="fr",
    name="French",
    context={
        "PHONE": ["téléphone", "tél", "portable", "mobile"],
        "PASSPORT": ["passeport"],
        "ADDRESS": ["code postal"],
        "REFERENCE": ["numéro de commande", "référence", "numéro de facture"],
        "BANK_ACCOUNT": ["numéro de compte", "compte bancaire"],
    },
    recognizers=lambda: [
        LatinNameRecognizer(
            "fr",
            r"je[ \t]+m['’]appelle|mon[ \t]+nom[ \t]+est|nom(?:[ \t]+complet)?(?=\s*:)"
            r"|madame|monsieur|mme|mlle|m|docteur|docteure|dr|dre|patient(?:e)?",
            "de du des la le van von",
            "est merci numéro dossier malade docteur le la les vous votre ce mon monsieur madame",
        )
    ],
)

DE = LanguagePack(
    code="de",
    name="German",
    context={
        "PHONE": ["Telefon", "Handy", "Mobilnummer", "Rufnummer"],
        "PASSPORT": ["Reisepass", "Passnummer", "Reisepassnummer"],
        "ADDRESS": ["Postleitzahl", "PLZ"],
        "REFERENCE": ["Aktenzeichen", "Rechnungsnummer", "Bestellnummer", "Buchungsnummer"],
        "BANK_ACCOUNT": ["Kontonummer", "Bankkonto"],
    },
    recognizers=lambda: [
        LatinNameRecognizer(
            "de",
            r"ich[ \t]+hei(?:ß|ss)e|mein[ \t]+name[ \t]+ist|name(?=\s*:)"
            r"|herrn?|frau|doktor|dr|patient(?:in)?|professor(?:in)?",
            "von van der den zu zur zum de",
            "sie ihnen ist heute morgen arzt ärztin doktor dr patient patientin hat im herr frau "
            "schmerzen hilfe termin bitte danke wir und kommt",
        )
    ],
)

ES = LanguagePack(
    code="es",
    name="Spanish",
    context={
        "PHONE": ["teléfono", "teléfono móvil", "celular", "móvil"],
        "PASSPORT": ["pasaporte"],
        "ADDRESS": ["código postal", "codigo postal"],
        "REFERENCE": ["número de reserva", "número de factura", "referencia", "número de pedido"],
        "BANK_ACCOUNT": ["cuenta bancaria", "número de cuenta"],
    },
    recognizers=lambda: [
        LatinNameRecognizer(
            "es",
            r"me[ \t]+llamo|mi[ \t]+nombre[ \t]+es|nombre(?:[ \t]+completo)?(?=\s*:)"
            r"|señor(?:a|ita)?|sr|sra|srta|doctor(?:a)?|dr|dra|paciente",
            "de del la los las y",
            "es está gracias doctor doctora paciente el se mi su un una nombre hoy mañana número",
        )
    ],
)
