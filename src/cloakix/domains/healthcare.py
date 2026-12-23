"""Healthcare domain: medical record numbers (MRN) and insurance numbers.

MRN formats differ between hospitals (plain digits, letters + digits, with dashes),
so they are detected from context words such as "MRN" or "رقم الملف".
Unlabelled long numbers are still caught by the general ``ID_NUMBER`` safety net.
"""

from __future__ import annotations

from cloakix.packs import DomainPack
from cloakix.recognizers.base import Pattern, PatternRecognizer, Recognizer
from cloakix.recognizers.common import ID_TOKEN, not_a_date

CONTEXT = {
    "ur": {
        "MRN": [
            "فائل نمبر",
            "مریض نمبر",
            "میڈیکل ریکارڈ",
            "ہسپتال نمبر",
            "ایم آر این",
            "mrn",
            "رجسٹریشن نمبر",
            "مریض کا نمبر",
            "طبی ریکارڈ",
        ],
        "INSURANCE": ["بیمہ نمبر", "بیمہ کارڈ", "انشورنس", "پالیسی نمبر", "رکنیت نمبر"],
    },
    "ur-Latn": {
        "MRN": ["file number", "file ka number", "mareez number", "registration number", "mrn"],
        "INSURANCE": ["beema number", "bima number", "insurance number", "policy number"],
    },
    "hi": {
        "MRN": [
            "मरीज नंबर",
            "मरीज़ नंबर",
            "मरीज संख्या",
            "मरीज़ संख्या",
            "रोगी संख्या",
            "पंजीकरण संख्या",
            "फाइल नंबर",
            "फ़ाइल नंबर",
            "मेडिकल रिकॉर्ड",
            "MRN",
        ],
        "INSURANCE": ["बीमा संख्या", "बीमा नंबर", "पॉलिसी नंबर", "पॉलिसी संख्या"],
    },
    "fr": {
        "MRN": ["numéro de dossier", "n° de dossier", "dossier médical", "numéro patient"],
        "INSURANCE": ["assurance", "numéro de police", "numéro d'assuré", "numéro d’assuré"],
    },
    "de": {
        "MRN": ["Patientennummer", "Patienten-Nr", "Patienten-ID", "Krankenakte"],
        "INSURANCE": [
            "Versicherungsnummer",
            "Versichertennummer",
            "Policennummer",
            "Krankenversichertennummer",
            "KVNR",
        ],
    },
    "es": {
        "MRN": ["historia clínica", "historia clinica", "expediente médico", "número de paciente"],
        "INSURANCE": ["póliza", "poliza", "número de seguro", "número de afiliado"],
    },
    "en": {
        "MRN": [
            "mrn",
            "mr#",
            "mr no",
            "mr number",
            "medical record",
            "medical record number",
            "record no",
            "record number",
            "file",
            "file no",
            "file number",
            "file#",
            "hospital no",
            "hospital number",
            "patient no",
            "patient number",
            "patient id",
            "health record",
            "health id",
        ],
        "INSURANCE": [
            "insurance",
            "insurance no",
            "insurance number",
            "insurance card",
            "policy",
            "policy no",
            "policy number",
            "member id",
            "member no",
            "membership",
        ],
    },
    "ar": {
        "MRN": [
            "ملف",
            "رقم الملف",
            "ملفي",
            "رقم ملفي",
            "الملف الطبي",
            "رقم المريض",
            "الرقم الطبي",
            "السجل الطبي",
            "رقم السجل",
            "سجل طبي",
            "رقم المراجع",
        ],
        "INSURANCE": [
            "تأمين",
            "التأمين",
            "بطاقة التأمين",
            "رقم التأمين",
            "بوليصة",
            "وثيقة التأمين",
            "رقم العضوية",
            "العضوية",
        ],
    },
}


def _recognizers() -> list[Recognizer]:
    return [
        PatternRecognizer(
            "mrn",
            "MRN",
            [Pattern(ID_TOKEN, 0.15)],
            validator=not_a_date,
            validated_score=0.15,
            context_key="MRN",
            context_boost=0.6,
        ),
        PatternRecognizer(
            "insurance_number",
            "INSURANCE_NUMBER",
            [Pattern(ID_TOKEN, 0.15)],
            validator=not_a_date,
            validated_score=0.15,
            context_key="INSURANCE",
            context_boost=0.55,
        ),
    ]


PACK = DomainPack(code="healthcare", name="Healthcare", context=CONTEXT, recognizers=_recognizers)
