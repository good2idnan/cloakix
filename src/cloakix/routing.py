"""Small deterministic routing hints for scripts shared by several languages."""

from __future__ import annotations

import re
import unicodedata

_UR = re.compile("[ٹڈڑںھہۂےپچگکیژ]")
_AR = re.compile("[أإةى]")
_AR_WORDS = frozenset(
    [
        "في",
        "من",
        "الى",
        "أنا",
        "اسمي",
        "اسم",
        "السيد",
        "الدكتور",
        "دكتور",
        "شكرا",
        "على",
        "رقم",
        "ملف",
        "مريض",
    ]
)
_UR_WORDS = frozenset(["نام", "میرا", "کا", "ڈاکٹر", "جناب", "ہے", "میں", "سے", "نمبر", "مریض"])
_ROMAN = re.compile(
    r"\b(?:(?:mera|meri|(?:aap|ap|us|is)\s*ka)\s+(?:na?am|number|mobile|file)"
    r"|na?am\s+(?:likh(?:en|ein)|batay?e(?:n|in)?)|raa?bt(?:ay|e)\s+ke\s+liye"
    r"|(?:beema|bima)\s+number|ghar\s+(?:par|pe)|ne\s+(?:call|kaha)"
    r"|(?:hospital|aspatal)\s+(?:gay[aei]|jaay?en?g[ei]|jayen?g[ei])"
    r"|(?:aaye|aayi|aaya)\s+(?:hai[n]?|tha|thi|thay|the)"
    r"|(?:boh[ou]t|bohat|bahut|buhat)\s+ach+h?[aie]y?"
    r"|(?:kal|aaj|ghar|tayyar|acha|ache|achay|achha|mujhe|ka|ki)\s+"
    r"(?:hai[n]?|tha|thi|aaye(?:ng[ei])?|aaenge|aana|par|report|naam)"
    r"|(?:ko|se)\s+(?:baat|bula|milna)|(?:ne|par)\s+(?:phone|hai[n]?))\b",
    re.I,
)
_LATIN_CUES = {
    "fr": re.compile(
        r"\b(?:bonjour|merci|je m['’]appelle|mon nom|madame|monsieur|mme|docteur|"
        r"dossier|téléphone|passeport|avec|pour|est|vous|demain|appelé|médecin)\b",
        re.I,
    ),
    "de": re.compile(
        r"\b(?:ich|mein|heiße|heisse|guten|danke|frau|herrn?|heute|morgen|und|für|"
        r"ist|der|die|das|kommt|arzt|patientennummer|angerufen|reisepass)\b",
        re.I,
    ),
    "es": re.compile(
        r"\b(?:hola|gracias|me llamo|mi nombre|señor(?:a)?|sra|dra|teléfono|hoy|mañana|"
        r"para|por|paciente|llamó|espera|está|pasaporte)\b",
        re.I,
    ),
}


def _latin_language(text: str, enabled: frozenset[str], hint: str | None) -> str:
    roman = bool({"ur", "ur-Latn"} & enabled)
    if roman and (hint in {"ur", "ur-Latn"} or _ROMAN.search(text)):
        return "ur-Latn"
    if hint in {"fr", "de", "es", "en"}:
        return hint
    options = enabled.intersection(_LATIN_CUES)
    matches = [code for code in options if _LATIN_CUES[code].search(text)]
    if len(matches) == 1:
        return matches[0]
    if "en" in enabled:
        return "en"
    if roman:
        options = options.union({"ur-Latn"})
    if len(options) > 1:
        return "mul"  # ambiguous Latin text can still use the shared model
    return next(iter(options), "und")


def script(ch: str) -> str:
    if ch.isascii():
        return "latin"
    name = unicodedata.name(ch, "")
    for family in ("ARABIC", "LATIN", "DEVANAGARI"):
        if name.startswith(family):
            return family.lower()
    return "other"


def word_runs(word: str, offset: int) -> list[tuple[int, int, str]]:
    """Split joined scripts while preserving punctuation on the preceding run."""
    start = 0
    current = ""
    result = []
    for i, ch in enumerate(word):
        if not ch.isalpha():
            continue
        family = script(ch)
        if current and family != current:
            result.append((offset + start, offset + i, current))
            start = i
        current = family
    if current:
        result.append((offset + start, offset + len(word), current))
    return result


def language(text: str, family: str, enabled: frozenset[str], hint: str | None) -> str:
    """Resolve one same-script phrase. Uncertain shared Arabic script is undetermined."""
    if family == "latin":
        return _latin_language(text, enabled, hint)
    if family == "devanagari":
        return "hi" if "hi" in enabled else "und"
    if family != "arabic":
        return "und"
    candidates = enabled & {"ar", "ur"}
    if len(candidates) < 2:
        if ("ur" not in candidates and _UR.search(text)) or (
            "ar" not in candidates and _AR.search(text)
        ):
            return "und"
        return next(iter(candidates), "und")
    words = set(re.findall(r"[^\W\d_]+", text))
    ur = bool(_UR.search(text) or words & _UR_WORDS)
    ar = bool(_AR.search(text) or words & _AR_WORDS)
    if ur != ar:
        return "ur" if ur else "ar"
    return hint if hint in candidates else "und"
