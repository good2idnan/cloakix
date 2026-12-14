"""Rule-based person-name recognizers.

They catch names that follow a title or an introducing phrase
("Dr. Sara Ali", "الدكتور خالد الحربي", "اسمي محمد", "ابني عبد الله").
They work without any ML model and complement the NER models.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from cloakix.normalize import fold
from cloakix.normalize import fold_keep_maqsura as _fold_keep_maqsura
from cloakix.recognizers.base import AnalysisInput, Detection, Recognizer

_AR_LETTERS = "ء-يٮ-ۓەۺ-ۼ"
_AR_WORD = re.compile(f"[{_AR_LETTERS}]+")
_SPACES = re.compile(r"[ \t]+")

# Particles that are part of Arabic names (folded spelling): bin, bint, abu, umm, abd, al.
AR_NAME_CONNECTORS = frozenset(["بن", "بنت", "ابن", "ابو", "ابا", "ام", "عبد", "ال"])
# Connectors that may start a name after a weak title: "المريض ابو فهد", "المريض عبد الله".
# "بنت", "ابن" and "ام" are left out: "المريضة بنت صغيرة", "المريض ابن 70 سنة".
_AR_WEAK_TITLE_CONNECTORS = frozenset(["ابو", "عبد"])


def _arabic_title_variants(title: str) -> set[str]:
    """Add attached prefixes: و/ف/ب/ك + title, and ل + title (الدكتور -> للدكتور)."""
    variants = {title}
    for prefix in ("و", "ف", "ب", "ك"):
        variants.add(prefix + title)
    if title.startswith("ال"):
        for prefix in ("لل", "ولل", "فلل"):
            variants.add(prefix + title[2:])
    else:
        variants.add("ل" + title)
    return variants


class ArabicTitleNameRecognizer(Recognizer):
    """Names after Arabic titles.

    The first word after a title is taken unless it is a stop word or verb. Later words are
    added only when they are clearly part of a name: a family name with "ال" (الحربي),
    a connector or the word after one (عبد الله، بن سعيد), or a common given name
    (محمد صالح). So "ابني فهد تعب كثير" gives "فهد", not "فهد تعب". A first word starting
    with the conjunction "و" is not a name unless it is a known one (وليد): "زوجي وعياله".

    ``weak_titles`` are words that are usually common nouns ("المريض" = the patient). After
    them a name must start with a common given name or "ابو"/"عبد", so "يتركون المريض بدون
    اهتمام" keeps its meaning; other names there are left to the NER model. A given name in
    ``ambiguous_names`` is also an everyday adjective ("المريض متعب جدا" = the patient is
    tired), so after a weak title it needs a second name part ("المريض سعيد الغامدي").

    Stop words are matched on folded text, so "الي" still stops like "الى". A stop word that
    folds onto a known name only through ى -> ي ("على" = on, "علي" = Ali) is matched on its own
    spelling instead: "الدكتور علي ممتاز" gives "علي", "الدكتور على طول" gives nothing. A stop
    word spelled exactly like a known name ("لطيفة" = kind, or the name Latifa) keeps its stop
    word reading, except as the first word after a strong title ("اسمها لطيفة").
    """

    name = "person_title_ar"

    def __init__(
        self,
        titles: Iterable[str],
        strong_titles: Iterable[str],
        stopwords: Iterable[str],
        skip_words: Iterable[str] = (),
        known_names: Iterable[str] = (),
        score: float = 0.65,
        strong_score: float = 0.8,
        max_words: int = 4,
        weak_titles: Iterable[str] = (),
        ambiguous_names: Iterable[str] = (),
    ) -> None:
        titles, strong_titles, weak_titles = list(titles), list(strong_titles), list(weak_titles)
        stopwords, known_names = list(stopwords), list(known_names)
        self.skip_words = frozenset(fold(w) for w in skip_words)
        self.known_names = frozenset(fold(w) for w in known_names)
        # Stop words that fold onto a known name only through ى -> ي ("على" -> "علي") are
        # matched on their unfolded spelling; all others on the folded text.
        name_spellings = {_fold_keep_maqsura(w) for w in known_names}
        spelled = {
            w
            for w in stopwords
            if fold(w) in self.known_names and _fold_keep_maqsura(w) not in name_spellings
        }
        self.stopwords = frozenset(fold(w) for w in stopwords if w not in spelled)
        self.spelled_stopwords = frozenset(_fold_keep_maqsura(w) for w in spelled)
        self.ambiguous_names = frozenset(fold(w) for w in ambiguous_names)
        # A following title starts a new name: "الدكتور خالد والدكتورة نورة".
        self.title_words: frozenset[str] = frozenset(
            v
            for t in [*titles, *strong_titles, *weak_titles]
            for v in _arabic_title_variants(fold(t))
        )
        self.score = score
        self.strong_score = strong_score
        self.max_words = max_words
        self._title_re = self._compile(titles)
        self._strong_re = self._compile(strong_titles)
        self._weak_re = self._compile(weak_titles)

    @staticmethod
    def _compile(titles: Iterable[str]) -> re.Pattern[str] | None:
        variants: set[str] = set()
        for t in titles:
            variants |= _arabic_title_variants(fold(t))
        if not variants:
            return None
        alts = "|".join(
            re.escape(v).replace(r"\ ", r"\s+") for v in sorted(variants, key=len, reverse=True)
        )
        return re.compile(rf"(?<![{_AR_LETTERS}])(?:{alts})(?![{_AR_LETTERS}])[ \t]*[./:]?")

    def _is_described_by_al(self, word: str) -> bool:
        """An "ال…ة" word is a description, not a name: "الدكتورة البديلة" (the substitute),
        "الجديدة", "المناوبة". Women's names do not take "ال"; known names stay ("الجوهرة")."""
        return (
            word.startswith("ال")
            and word.endswith("ه")  # folded: ة -> ه
            and len(word) > 4
            and word not in self.known_names
        )

    def _continues_name(self, word: str) -> bool:
        """Whether a word after the first name word still belongs to the name."""
        if word in AR_NAME_CONNECTORS or word in self.known_names:
            return True
        if self._is_described_by_al(word):
            return False  # "الدكتورة سارة الجديدة": the name is "سارة"
        return word.startswith("ال") and len(word) > 3  # family or tribe name: الحربي

    def _starts_name_after_weak_title(self, words: list[tuple[int, int, str]]) -> bool:
        first = words[0][2]
        if first in self.ambiguous_names:
            return len(words) > 1
        return first in self.known_names or first in _AR_WEAK_TITLE_CONNECTORS

    def _stops_name(self, word: str, spelling: str, first_after_strong: bool) -> bool:
        """Whether a folded ``word`` (``spelling`` before folding) is a stop word here."""
        if _fold_keep_maqsura(spelling) in self.spelled_stopwords:
            return True  # "على" (on), even after a strong title: "اسم المريض على الملف غلط"
        if word not in self.stopwords:
            return False
        return not (first_after_strong and word in self.known_names)  # "اسمها لطيفة"

    def _name_after(
        self, data: AnalysisInput, pos: int, weak: bool = False, strong: bool = False
    ) -> tuple[int, int] | None:
        text = data.folded  # same offsets as data.text: fold() keeps the length
        words: list[tuple[int, int, str]] = []
        skipped = 0
        prev_connector = False
        while len(words) < self.max_words:
            sp = _SPACES.match(text, pos)
            if sp:
                pos = sp.end()
            wm = _AR_WORD.match(text, pos)
            if not wm:
                break
            word = wm.group()
            if not words and word in self.skip_words and skipped < 2:
                skipped += 1  # e.g. "الدكتور الاستشاري خالد": skip the job title
                pos = wm.end()
                continue
            if word in self.title_words:
                break
            if not prev_connector and (
                len(word) < 2
                or self._stops_name(word, data.text[wm.start() : wm.end()], strong and not words)
            ):
                break
            if not words and word.startswith("و") and word not in self.known_names:
                break  # conjunction: "احترام المريض وخصوصيته", "زوجي وعياله"
            if not words and self._is_described_by_al(word):
                break  # "ورفضت الدكتورة البديلة": a description, not a name
            if not words and word.startswith("لل") and word not in self.known_names:
                break  # "لل…" (for the …) never starts a name: "الدكتور للكشف", "للاسف"
            if words and not prev_connector and not self._continues_name(word):
                break
            words.append((wm.start(), wm.end(), word))
            prev_connector = word in AR_NAME_CONNECTORS
            pos = wm.end()
        while words and words[-1][2] in AR_NAME_CONNECTORS:
            words.pop()
        if not words or (weak and not self._starts_name_after_weak_title(words)):
            return None
        return words[0][0], words[-1][1]

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        out = []
        for regex, score, weak, strong in (
            (self._title_re, self.score, False, False),
            (self._strong_re, self.strong_score, False, True),
            (self._weak_re, self.score, True, False),
        ):
            if regex is None:
                continue
            for m in regex.finditer(data.folded):
                span = self._name_after(data, m.end(), weak, strong)
                if span:
                    out.append(Detection("PERSON", span[0], span[1], score, self.name))
        return out


_LATIN = r"A-Za-zÀ-ÖØ-öø-ɏḀ-ỿ"
_EN_NAME_WORD = rf"[A-ZÀ-ÖØ-Þ][{_LATIN}\u0300-\u036f'’\-]+"
_EN_CONNECTOR = r"(?:bin|bint|ibn|al|el|abu|abd|abdul|van|von|de|da)"
EN_NAME_CONNECTORS = frozenset(["bin", "bint", "ibn", "al", "el", "abu", "abd", "abdul"])
# A name token in any case, including Arabizi spellings with digits: "ahmed", "5aled", "3li".
_EN_TOKEN = re.compile(
    rf"(?=[{_LATIN}0-9'’\-]*[{_LATIN}])[{_LATIN}0-9][{_LATIN}0-9\u0300-\u036f'’\-]*"
)


def _en_word_in(token: str, words: frozenset[str]) -> bool:
    """Whether a token, or the part before its apostrophe ("didn't" -> "didn"), is in ``words``."""
    low = token.lower().strip("'-")
    return low in words or low.split("'")[0] in words


def _title_regex(titles: Iterable[str]) -> re.Pattern[str] | None:
    alts = "|".join(
        re.escape(t).replace(r"\ ", r"\s+") for t in sorted(set(titles), key=len, reverse=True)
    )
    return re.compile(rf"(?<![{_LATIN}])(?i:{alts})\.?:?[ \t]+") if alts else None


class EnglishTitleNameRecognizer(Recognizer):
    """Names after English titles.

    Capitalised names are taken after any title ("Dr. Sara Al-Qahtani"). After the titles in
    ``lowercase_titles`` ("dr", "nurse", "my son"…), lowercase and Arabizi names are accepted
    too ("thanks dr ahmed", "dr 5aled"), stopping at the first word in ``stopwords``.

    ``common_words`` are words that are never names, in any case. A capitalised name stops at
    them, so comments in Title Case keep their meaning: "The Doctor Was Rude" finds nothing,
    "Dr. Ahmed Was Rude" finds "Ahmed". Contractions are matched by the part before the
    apostrophe, so "didn" in ``stopwords`` also stops "the nurse didn't give".

    ``english_words`` is a dictionary of everyday words: after a lowercase title, a lowercase
    word in it is not a name ("the nurse missed my dose"), while "thanks dr ahmed" still is.
    """

    name = "person_title_en"

    def __init__(
        self,
        titles: Iterable[str],
        strong_titles: Iterable[str],
        stopwords: Iterable[str] = (),
        lowercase_titles: Iterable[str] = (),
        score: float = 0.65,
        strong_score: float = 0.8,
        lowercase_score: float = 0.6,
        common_words: Iterable[str] = (),
        english_words: Iterable[str] = (),
    ) -> None:
        titles, strong_titles = list(titles), list(strong_titles)
        self.english_words = frozenset(english_words)
        name = rf"{_EN_NAME_WORD}(?:[ \t]+(?:{_EN_CONNECTOR}[ \t\-]+)?{_EN_NAME_WORD}){{0,3}}"
        self._patterns = []
        for group, sc in ((titles, score), (strong_titles, strong_score)):
            title_re = _title_regex(group)
            if title_re is not None:
                regex = re.compile(title_re.pattern + rf"(?P<name>{name})")
                self._patterns.append((regex, sc))
        self.stopwords = frozenset(w.lower() for w in stopwords)
        self.common_words = frozenset(w.lower() for w in common_words)
        self.title_words = frozenset(
            w.lower() for t in [*titles, *strong_titles] for w in t.split()
        )
        self.lowercase_score = lowercase_score
        self._lowercase_re = _title_regex(lowercase_titles)

    def _cut_at_common_word(self, text: str, start: int, end: int) -> tuple[int, int] | None:
        """The part of a capitalised name before its first common word (none if it starts
        with one). A word right after a connector stays: "Abd Allah"."""
        name_end = None
        prev_connector = False
        for tm in _EN_TOKEN.finditer(text, start, end):
            low = tm.group().lower()
            if not prev_connector and _en_word_in(tm.group(), self.common_words):
                break
            prev_connector = low in EN_NAME_CONNECTORS
            if not prev_connector:
                name_end = tm.end()
        return (start, name_end) if name_end is not None else None

    def _any_case_name_after(self, text: str, pos: int) -> tuple[int, int] | None:
        words: list[tuple[int, int, bool]] = []  # (start, end, is_connector)
        while sum(not w[2] for w in words) < 3:
            if words:
                sp = _SPACES.match(text, pos)
                if not sp:
                    break
                pos = sp.end()
            tm = _EN_TOKEN.match(text, pos)
            if not tm:
                break
            low = tm.group().lower().strip("'-")
            connector = low in EN_NAME_CONNECTORS
            if connector and not words:
                break
            everyday_word = tm.group().islower() and _en_word_in(low, self.english_words)
            if not connector and (
                _en_word_in(low, self.stopwords)
                or low in self.title_words
                or len(low) < 2
                or everyday_word
            ):
                break
            words.append((tm.start(), tm.end(), connector))
            pos = tm.end()
        while words and words[-1][2]:
            words.pop()
        return (words[0][0], words[-1][1]) if words else None

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        out = []
        for regex, score in self._patterns:
            for m in regex.finditer(data.text):
                span = self._cut_at_common_word(data.text, m.start("name"), m.end("name"))
                if span:
                    out.append(Detection("PERSON", *span, score, self.name))
        if self._lowercase_re is not None:
            # Lowercase English title rules can interpret Roman Urdu adjectives
            # as a person, e.g. "doctor bohat achay hain".
            runs = iter(data.segments)
            run = next(runs, None)
            for m in self._lowercase_re.finditer(data.text):
                while run is not None and run[1] <= m.end():
                    run = next(runs, None)
                if run and run[0] <= m.end() and run[2] in {"ur-Latn", "fr", "de", "es"}:
                    continue
                span = self._any_case_name_after(data.text, m.end())
                if span:
                    out.append(Detection("PERSON", *span, self.lowercase_score, self.name))
        return out
