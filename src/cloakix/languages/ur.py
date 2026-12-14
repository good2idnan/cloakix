"""Urdu and Roman Urdu introductions, titles and identifier labels."""

from __future__ import annotations

import re

from cloakix.languages.latin import LatinNameRecognizer
from cloakix.packs import LanguagePack
from cloakix.recognizers.introductions import IntroductionRecognizer, SubjectNameRecognizer

CONTEXT = {
    "PHONE": ["موبائل", "فون", "رابطہ", "واٹس ایپ", "mobile", "phone", "rabta"],
    "PASSPORT": ["پاسپورٹ", "پاس پورٹ", "passport"],
    "NATIONAL_ID": ["شناختی کارڈ", "قومی شناخت", "اقامہ"],
    "ADDRESS": ["پوسٹل کوڈ", "ڈاک کا کوڈ", "پوسٹ کوڈ"],
    "REFERENCE": ["رسید نمبر", "بکنگ نمبر", "ٹکٹ نمبر", "حوالہ نمبر"],
    "BANK_ACCOUNT": ["اکاؤنٹ نمبر", "بینک کھاتہ"],
}

_INTRO = re.compile(
    r"(?<!\w)(?:(?:میرا|مریض کا|مریضہ کا|ان کا|اس کا|والد کا)[ \t]+نام"
    r"|نام|ڈاکٹر|جناب|محترمہ|محترم|مسٹر|مسز|مریضہ?)"
    r"(?!\w)[ \t]*[.:：]?[ \t]*"
)
_ROMAN = re.compile(
    r"(?<!\w)(?:(?:mera|meri|(?:us|is|aap|ap)[ \t]*ka)[ \t]+na?am"
    r"|na?am(?=[ \t]*:)|janab|mohtarma)\b[ \t]*[:.]?[ \t]*",
    re.I,
)
_NATIVE_WORD = re.compile(r"[ء-يٮ-ۓەۺ-ۼ]{2,40}(?![ء-يٮ-ۓەۺ-ۼ])")
_LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]{1,39}(?![A-Za-z'’-])")
_STOP = frozenset(
    """
ہے ہیں ہوں تھا تھی تھے ہو گا گی گے کا کی کے کو سے پر تک ایک میں اور یا نے بھی تو یہ وہ
بہت اچھا اچھے اچھی برا خراب بہترین مہربان نہیں آج کل اب یہاں وہاں نمبر فون موبائل
کارڈ فائل مریض مریضہ ڈاکٹر جناب نام صاحب صاحبہ آپ وہ میرا بتائیں درج لکھیں کیا
آئے آئی آیا ملا ملی ملاقات ہسپتال شکریہ علاج دوا درد وقت دستیاب ہیںجی
""".split()
)
_ROMAN_STOP = frozenset(
    """
hai hain hoon hun tha thi ka ki ke ko se aur ya mein main mera meri aap ap
number mobile phone patient doctor is and from please called sent
achay ache acha achi achha bohat bohot bahut buhat nahi theek kya likhen likhein batayen kal
aaj ko ke liye aana aa ne par tak bhi ki sir sahab sahib ji the was will very good said came called
""".split()
)


_SUBJECT_STOP = _STOP.union(
    "ہم آپ وہ دو لوگ کچھ سارے کئی سب ٹیم خون ٹیسٹ لیب رپورٹ معائنہ گھر مریضوں اسپتال "
    "محترم محترمہ مسٹر مسز".split()
)
_PREDICATE = (
    r"(?:(?:ہسپتال|اسپتال)[ \t]+)?(?:آئے|آئی|آئیں|آیا|گیا|گئیں|گئے|گئی|جائیں)"
    r"|گھر[ \t]+پر|کی[ \t]+(?:رپورٹ|فائل)|نے[ \t]+(?:فون|کال|کہا)|سے[ \t]+بات"
)
_ROMAN_SUBJECT_STOP = _ROMAN_STOP.union(
    "hum wo woh log kuch bohot sab do dono team dr mareez patients test tests blood lab "
    "results report ghar hospital naam nam my your our new medical health janab mohtarma".split()
)
_ROMAN_PREDICATE = (
    r"(?:(?:hospital|aspatal)[ \t]+)?(?:aay?e(?:ga|gi|nge|ngi)?|aaya|aayi|ayi|aa[ \t]+rah[ai]"
    r"|gay[aei]|gayi|jayen?g[ei]|jaayen?g[ei])"
    r"|ghar[ \t]+(?:par|pe)|ki[ \t]+(?:report|file)"
    r"|ne[ \t]+(?:kaha|phone|call)|se[ \t]+(?:baat|milna)|ko[ \t]+(?:bula|bhej)"
)

PACK = LanguagePack(
    code="ur",
    name="Urdu",
    context=CONTEXT,
    recognizers=lambda: [
        IntroductionRecognizer("ur_introduction", _INTRO, _NATIVE_WORD, _STOP),
        SubjectNameRecognizer("ur_subject", _NATIVE_WORD, _SUBJECT_STOP, "آج|کل", _PREDICATE),
    ],
)

ROMAN = LanguagePack(
    code="ur-Latn",
    name="Roman Urdu",
    context={
        "PHONE": ["mobile", "phone", "rabta", "raabta"],
        "PASSPORT": ["passport"],
        "ADDRESS": ["postal code", "dak ka code"],
        "REFERENCE": ["booking number", "raseed number"],
        "BANK_ACCOUNT": ["account number"],
    },
    recognizers=lambda: [
        IntroductionRecognizer("roman_ur_introduction", _ROMAN, _LATIN_WORD, _ROMAN_STOP, 0.65),
        LatinNameRecognizer("ur_latn", r"doctor|dr", "bin bint", " ".join(_ROMAN_STOP)),
        SubjectNameRecognizer(
            "roman_ur_subject", _LATIN_WORD, _ROMAN_SUBJECT_STOP, "aaj|kal", _ROMAN_PREDICATE
        ),
    ],
)
