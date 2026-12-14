"""Pakistan formats. Sources and scope are listed in docs/urdu-pakistan.md."""

from __future__ import annotations

from cloakix.packs import RegionPack
from cloakix.recognizers.base import Pattern, PatternRecognizer, Recognizer
from cloakix.recognizers.phone import PhoneRule

# PTA plan, ITU bulletin 1233. Mobiles and the Karachi/Lahore fixed-line subset.
PHONE = PhoneRule(country="pk", calling_code="92", national=r"3[0-6][0-9]{8}|(?:21|42)3[0-9]{7}")

CITIES = (
    "Karachi",
    "Lahore",
    "Islamabad",
    "Rawalpindi",
    "Faisalabad",
    "Multan",
    "Peshawar",
    "Quetta",
    "Gujranwala",
    "Sialkot",
    "کراچی",
    "لاہور",
    "اسلام آباد",
    "راولپنڈی",
    "فیصل آباد",
    "ملتان",
    "پشاور",
    "کوئٹہ",
    "گوجرانوالہ",
    "سیالکوٹ",
)

# Bind compact IDs and tax references directly to the label. A distant label must
# not reclassify an unrelated 13- or 7-digit value elsewhere in a medical note.
_SEPARATOR = r"(?:[ \t]+(?:number|no\.?|نمبر))?[ \t]*[:#-]?[ \t]*"
_ID = r"(?<!\w)(?:cnic|nicop|شناختی کارڈ|شناختی نمبر|قومی شناخت|ntn)" + _SEPARATOR
_TAX = r"(?<!\w)(?:ntn|national tax number|ٹیکس نمبر)" + _SEPARATOR
_DASHED = r"[0-9]{5}-[0-9]{7}-[0-9]"


def _recognizers() -> list[Recognizer]:
    return [
        PatternRecognizer(
            "pk_identity",
            "NATIONAL_ID",
            [
                Pattern(rf"(?<![\w-]){_DASHED}(?![\w-])", 0.85),
                Pattern(_ID + rf"(?P<value>{_DASHED}|[0-9]{{13}})(?![\w-])", 0.95),
            ],
        ),
        PatternRecognizer(
            "pk_ntn", "REFERENCE_NUMBER", [Pattern(_TAX + r"(?P<value>[0-9]{7})(?![\w-])", 0.85)]
        ),
    ]


PACK = RegionPack(
    code="pk", name="Pakistan", phone_rules=[PHONE], cities=CITIES, recognizers=_recognizers
)
