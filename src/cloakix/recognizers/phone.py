"""Phone number recognizer driven by per-country rules (see ``cloakix.regions``)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from cloakix.recognizers.base import AnalysisInput, Detection, Recognizer


@dataclass(frozen=True)
class PhoneRule:
    """How phone numbers look in one country.

    Attributes:
        country: region code, e.g. ``"sa"``.
        calling_code: international calling code without ``+``, e.g. ``"966"``.
        national: regex for the national significant number (no trunk prefix).
        trunk_prefix: digit dialled before the national number locally (``"0"``), or ``""``.
        bare_local: optional regex for numbers written locally without any prefix
            (8-digit countries such as Qatar or Kuwait, or a Saudi mobile without its 0).
            Written in one piece ("55123456") they score low and need a context word such
            as "mobile" / "جوال" to be masked as PHONE (the long-number safety net still
            masks them as ID_NUMBER). Written in phone-style groups ("5512 3456") they
            are masked as PHONE on their own.
    """

    country: str
    calling_code: str
    national: str
    trunk_prefix: str = "0"
    bare_local: str | None = None


# A run of digits with optional separators: "+966 55 123 4567", "(055) 123-4567", "0551234567".
_CANDIDATE = re.compile(r"(?<![0-9A-Za-z])(?:\+|\()?[0-9][0-9 \-.()]*[0-9](?![0-9A-Za-z])")
_GROUP = re.compile(r"\+?[0-9]+")
_SEPARATORS = str.maketrans("", "", " +-.()")
_YEAR = r"(?:19|20|13|14)[0-9]{2}"
_DATE_SHAPE = re.compile(
    r"[0-9]{1,2}[\-.][0-9]{1,2}[\-.][0-9]{2,4}|[0-9]{4}[\-.][0-9]{1,2}[\-.][0-9]{1,2}"
    rf"|[0-9]{{1,2}} [0-9]{{1,2}} {_YEAR}|{_YEAR} [0-9]{{1,2}} [0-9]{{1,2}}"
)

# A phone number has at most 15 digits (E.164), so this also bounds the number of groups.
MAX_DIGITS = 15

SCORE_INTERNATIONAL = 0.9
SCORE_LOCAL = 0.75
SCORE_CALLING_CODE_NO_PLUS = 0.7
SCORE_UNKNOWN_INTERNATIONAL = 0.6
SCORE_BARE_LOCAL_GROUPED = 0.55
SCORE_BARE_LOCAL = 0.45

Classified = tuple[str, float, bool]  # (country, score, is a bare local number)


def _grouped_like_a_phone(groups: list[str]) -> bool:
    """Whether a bare local number written in several groups looks like a phone number.

    Round amounts are not: "3000-5000 ريال" is a price range, not "3000 5000".
    """
    return len(groups) > 1 and not all(g.endswith("00") for g in groups)


class PhoneRecognizer(Recognizer):
    name = "phone"

    def __init__(self, rules: Sequence[PhoneRule], context_boost: float = 0.35) -> None:
        # Longest calling codes first so "+971" is not mistaken for a shorter code.
        self.rules = sorted(rules, key=lambda r: len(r.calling_code), reverse=True)
        self._national = {r.country: re.compile(r.national) for r in self.rules}
        self._bare = {r.country: re.compile(r.bare_local) for r in self.rules if r.bare_local}
        self.context_boost = context_boost

    def _classify(self, digits: str, international: bool, plus: bool = False) -> Classified | None:
        if international:
            for rule in self.rules:
                if digits.startswith(rule.calling_code):
                    nsn = digits[len(rule.calling_code) :]
                    if rule.trunk_prefix and nsn.startswith(rule.trunk_prefix):
                        nsn = nsn[len(rule.trunk_prefix) :]  # "+966 055..." is common
                    if self._national[rule.country].fullmatch(nsn):
                        return rule.country, SCORE_INTERNATIONAL, False
            # Other countries: trust the "+" sign, but not a bare "00" prefix.
            if plus and 8 <= len(digits) <= MAX_DIGITS:
                return "intl", SCORE_UNKNOWN_INTERNATIONAL, False
            return None
        for rule in self.rules:
            tp = rule.trunk_prefix
            if (
                tp
                and digits.startswith(tp)
                and self._national[rule.country].fullmatch(digits[len(tp) :])
            ):
                return rule.country, SCORE_LOCAL, False
        for rule in self.rules:
            if digits.startswith(rule.calling_code) and self._national[rule.country].fullmatch(
                digits[len(rule.calling_code) :]
            ):
                return rule.country, SCORE_CALLING_CODE_NO_PLUS, False
        for rule in self.rules:
            bare = self._bare.get(rule.country)
            if bare is not None and bare.fullmatch(digits):
                return rule.country, SCORE_BARE_LOCAL, True
        return None

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        text = data.text
        out: list[Detection] = []
        # Runs such as "1 1 1 1 …" repeat the same digit strings; classify each one once.
        cache: dict[tuple[str, bool, bool], Classified | None] = {}
        for cand in _CANDIDATE.finditer(text):
            groups = [
                (cand.start() + g.start(), cand.start() + g.end())
                for g in _GROUP.finditer(cand.group())
            ]
            # Every group contains ASCII digits and optionally one leading plus sign.
            sizes = [e - s - int(text[s] == "+") for s, e in groups]
            i = 0
            while i < len(groups):
                # Windows of groups starting at group i, up to MAX_DIGITS digits, so even a
                # number written digit by digit ("0 5 5 1 2 3 4 5 6 7") fits.
                last, total = i - 1, 0
                while last + 1 < len(groups) and total + sizes[last + 1] <= MAX_DIGITS:
                    last += 1
                    total += sizes[last]
                hit = None
                # Longest valid number starting at group i wins.
                for j in range(last, i - 1, -1):
                    if total < 7:
                        break
                    total -= sizes[j]
                    start, end = groups[i][0], groups[j][1]
                    raw = text[start:end]
                    digits = raw.translate(_SEPARATORS)
                    international = raw.startswith("+") or digits.startswith("00")
                    if digits.startswith("00"):
                        digits = digits[2:]
                    key = (digits, international, raw.startswith("+"))
                    if key not in cache:
                        cache[key] = self._classify(*key)
                    result = cache[key]
                    if result is not None and not _DATE_SHAPE.fullmatch(raw):
                        hit = (start, end, result, j)
                        break
                if hit is None:
                    i += 1
                    continue
                start, end, (country, score, bare), j = hit
                # A bare local number in phone-style groups is a phone on its own, but only
                # when it is the whole run: "1 2 3 4 5 6 7 8 9 10" is a list, not a phone.
                whole_run = i == 0 and j == len(groups) - 1
                if bare and whole_run and _grouped_like_a_phone([text[s:e] for s, e in groups]):
                    score = SCORE_BARE_LOCAL_GROUPED
                if data.context.has_context(data.folded, "PHONE", start, end):
                    score = min(1.0, score + self.context_boost)
                out.append(Detection("PHONE", start, end, score, f"phone_{country}"))
                i = j + 1
        return out
