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
_AR_NEXT_WORD = re.compile(f"[ \t]([{_AR_LETTERS}]+)")
_AR_NEXT_LABEL = re.compile(f"(?:[ \t]+[{_AR_LETTERS}]+){{1,3}}[ \t]*[:：]")
_AFTER_COLON = re.compile(r"[:：][ \t]*\Z")

# Particles that are part of Arabic names (folded spelling): bin, bint, abu, umm, abd, al.
AR_NAME_CONNECTORS = frozenset(["بن", "بنت", "ابن", "ابو", "ابا", "ام", "عبد", "ال"])
# Connectors that may start a name after a weak title: "المريض ابو فهد", "المريض عبد الله".
# "بنت", "ابن" and "ام" are left out: "المريضة بنت صغيرة", "المريض ابن 70 سنة".
_AR_WEAK_TITLE_CONNECTORS = frozenset(["ابو", "عبد"])


# Labels for a name on a form, on folded text. A name in either script can follow them:
# "Patient name: خالد الحربي", "الاسم: John Smith".
_WHO = (
    "patient|doctor|physician|surgeon|consultant|nurse|employee|staff|guardian|parent|mother|father"
    "|child|baby|husband|wife|spouse|visitor|customer|client|member|beneficiary|insured|sponsor"
    "|companion|contact|emergency contact"
)
_WHO_AR = (
    "المريض|المريضه|الطبيب|الطبيبه|الدكتور|الدكتوره|الجراح|الاستشاري|الاستشاريه|الممرض|الممرضه"
    "|الموظف|الموظفه|المراجع|المراجعه|العميل|المستفيد|المستفيده|المرافق|المرافقه|الاب|الام|الزوج"
    "|الزوجه|الطفل|الطفله|المولود|ولي الامر|المومن عليه|المؤمن عليه|الكفيل|صاحب البطاقه"
)
_LABEL = (
    rf"(?:(?:{_WHO}|full|first|middle|last|family|given)(?:['’]?s)?[ \t]+name|surname"
    rf"|name[ \t]+of[ \t]+(?:the[ \t]+)?(?:{_WHO})"
    rf"|اسم[ \t]+(?:{_WHO_AR}|العائله)"
    r"|الاسم[ \t]+(?:الكامل|الثلاثي|الرباعي|الاول|الاخير|كاملا|ثلاثي|رباعي))"
)
_BOUNDARY = rf"(?<![{_AR_LETTERS}a-z])"
_NAME_LABEL = re.compile(
    rf"{_BOUNDARY}(?:(?:{_LABEL}|name|الاسم)[ \t]*[:：][ \t]*|{_LABEL}[ \t]+)"
    r"(?=\S)(?!name|اسم|الاسم)"
)
_NEVER_NAMES = frozenset(["dr", "doctor", "mr", "mrs", "ms", "miss", "mx", "prof", "professor"])
# The same people without "name". Only a word that can be a name counts after them.
_ROLE = r"dr|doctor|prof|professor|nurse|mr|mrs|ms|miss|eng|engineer|physician|surgeon|consultant"
_ROLE_BEFORE_ARABIC = re.compile(rf"{_BOUNDARY}(?:{_ROLE})(?![a-z])[ \t]*[.:]?[ \t]*:?[ \t]*")
_LABEL_CELL = re.compile(
    rf"(?:{_LABEL}|name|الاسم|patient|المريض|المريضه|{_ROLE}|(?:{_WHO_AR}))"
    r"(?:[ \t]*[(/|\-–\n]?[ \t]*(?:"
    rf"{_LABEL}|name|الاسم|patient|المريض|المريضه|{_ROLE}|(?:{_WHO_AR}))\)?)?[ \t]*[:：]?"
)


def is_name_label(text: str) -> bool:
    """Is a table cell or a line only a label for a person, such as "Patient name / الاسم"?"""
    return len(text) <= 80 and _LABEL_CELL.fullmatch(fold(text.strip())) is not None


def arabic_prefix_variants(title: str) -> set[str]:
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


# Letters that attach to the next word: "بحجة" (with a pretext), "لاعادة", "فالدكتور", "كذلك".
_AR_PREPOSITIONS = "بلفك"
# Imperfect verb prefixes, with hamza folded: يتمتع، تتألم، نقوم، أشكر.
_AR_IMPERFECT = "يتنا"
# Perfect verb endings with a subject or object pronoun: اخبرتني، عالجوني، تواصلت، راحوا.
_AR_VERB_ENDINGS = ("تني", "وني", "تنا", "ني", "وا", "ت")
# Words left in a name or signature: only punctuation, spaces and symbols may follow.
_AR_TEXT_END = re.compile(f"[^{_AR_LETTERS}A-Za-z0-9٠-٩]*$")
_AR_COORDINATION = re.compile(r"[ \t]+(?:او[ \t]+|و[ \t]*)")
# "من" and a place before a signature: "اخوكم من الجزائر …".
_AR_FROM_PLACE = re.compile(f"[ \t]+من[ \t]+[{_AR_LETTERS}]+")


def _alternatives(words: Iterable[str]) -> str:
    return "|".join(
        re.escape(w).replace(r"\ ", r"[ \t]+") for w in sorted(set(words), key=len, reverse=True)
    )


class ArabicTitleNameRecognizer(Recognizer):
    """Names after Arabic titles, scored by how much the words look like a name.

    A title (الدكتور، الممرضة) takes the next word when it can be a name: a given name from
    ``known_names``, or an unknown word that is not a verb, adverb, number, common noun,
    description or word with an attached preposition. Later words are added only when they
    clearly continue the name: a family name with "ال" (الحربي), a connector or the word after
    one (عبد الله، بن سعيد), or another given name (محمد صالح). So "ابني فهد تعب كثير" gives
    "فهد", not "فهد تعب", and "الممرضة تنادي علي الرقم" gives nothing.

    Scores follow the evidence, so ``score_threshold`` can separate them: ``known_score`` for
    a given name, ``ambiguous_score`` for a name that is also an everyday word ("منير") or for
    an unknown word followed by a family name, and ``score`` for a single unknown word. After a
    strong title ("اسمي") every name scores at least ``strong_score``.

    ``weak_titles`` are words that are usually not followed by a name: "المريض" (the patient),
    relatives ("ابني", "زوجتي") and job nouns ("موظف", "المشرف"). After them a name must start
    with a given name or "ابو"/"عبد", so "زوجي قادم في الطريق" keeps its meaning. A given name
    in ``ambiguous_names`` is also an everyday adjective ("المريض متعب جدا"), so after a weak
    title it needs a second name part ("المريض سعيد الغامدي").

    A name joined by "و" or "او" to a found name is taken when it is a given name ("الدكتورة
    رهف او غالية"). A name closing the text after ``signature_words`` ("اخوكم من الجزائر
    رابح حمودي") is taken with ``signature_score`` if unknown. ``place_signature_words``
    ("المريض") count only before "من" and a place. A given name before a department ("أسيل
    في قسم الاشعة") scores ``ambiguous_score``. An honorific inside an organization name
    ("مستشفى الشيخ خليفة") is ignored; a doctor's title there ("مستشفى الدكتور …") still
    marks a person, because masking is the safe choice.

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
        score: float = 0.55,
        strong_score: float = 0.8,
        max_words: int = 4,
        weak_titles: Iterable[str] = (),
        ambiguous_names: Iterable[str] = (),
        *,
        known_score: float = 0.85,
        ambiguous_score: float = 0.7,
        signature_score: float = 0.6,
        common_words: Iterable[str] = (),
        org_heads: Iterable[str] = (),
        org_honorifics: Iterable[str] = (),
        signature_words: Iterable[str] = (),
        place_signature_words: Iterable[str] = (),
        departments: Iterable[str] = (),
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
        self.common_words = frozenset(fold(w) for w in common_words) - self.known_names
        # A following title starts a new name: "الدكتور خالد والدكتورة نورة".
        self.title_words: frozenset[str] = frozenset(
            v
            for t in [*titles, *strong_titles, *weak_titles]
            for v in arabic_prefix_variants(fold(t))
        )
        self.score = score
        self.strong_score = strong_score
        self.known_score = known_score
        self.ambiguous_score = ambiguous_score
        self.signature_score = signature_score
        self.max_words = max_words
        self._title_re = self._compile(titles)
        self._strong_re = self._compile(strong_titles)
        self._weak_re = self._compile(weak_titles)
        heads = {v for h in org_heads for v in arabic_prefix_variants(fold(h))}
        self._org_honorifics = frozenset(fold(h) for h in org_honorifics)
        honorifics = _alternatives(self._org_honorifics) or "(?!)"
        self._org_re = (
            re.compile(
                rf"(?<![{_AR_LETTERS}])(?:{_alternatives(heads)})"
                rf"(?:[ \t]+(?:{honorifics}))*[ \t]*$"
            )
            if heads
            else None
        )
        self._signature_re = self._bare(signature_words)
        self._place_signature_re = self._bare(place_signature_words)
        depts = _alternatives(fold(d) for d in departments)
        self._department_re = (
            re.compile(
                rf"(?<![{_AR_LETTERS}])([{_AR_LETTERS}]{{2,}})[ \t]+"
                rf"(?:(?:في|من)[ \t]+|ب)(?:{depts})(?![{_AR_LETTERS}])"
            )
            if depts
            else None
        )

    @staticmethod
    def _compile(titles: Iterable[str]) -> re.Pattern[str] | None:
        variants: set[str] = set()
        for t in titles:
            variants |= arabic_prefix_variants(fold(t))
        if not variants:
            return None
        alts = "|".join(
            re.escape(v).replace(r"\ ", r"\s+") for v in sorted(variants, key=len, reverse=True)
        )
        return re.compile(rf"(?<![{_AR_LETTERS}])(?:{alts})(?![{_AR_LETTERS}])[ \t]*[./:]?")

    @staticmethod
    def _bare(words: Iterable[str]) -> re.Pattern[str] | None:
        alts = _alternatives(fold(w) for w in words)
        if not alts:
            return None
        return re.compile(rf"(?<![{_AR_LETTERS}])(?:{alts})(?![{_AR_LETTERS}])")

    # -- word tests ---------------------------------------------------------------------

    def _is_described_by_al(self, word: str) -> bool:
        """An "ال…ة" word is a description, not a name: "الدكتورة البديلة" (the substitute),
        "الجديدة", "المناوبة". Women's names do not take "ال"; known names stay ("الجوهرة")."""
        return (
            word.startswith("ال")
            and word.endswith("ه")  # folded: ة -> ه
            and len(word) > 4
            and word not in self.known_names
        )

    def _common(self, word: str) -> bool:
        """An everyday word, alone or after "ال" or an attached preposition or "و"."""
        if word in self.common_words or word in self.stopwords:
            return True
        if word.startswith("ال") and word[2:] in self.common_words:
            return True
        return word[:1] in _AR_PREPOSITIONS + "و" and word[1:] in self.common_words

    def _family_name(self, word: str) -> bool:
        """A word with "ال" that can be a family or tribe name: الحربي، المطيري، الراشد."""
        return (
            word.startswith("ال")
            and len(word) > 3
            and not self._common(word)
            and not self._is_described_by_al(word)
            and not (len(word) > 5 and word.endswith("ات"))  # plural noun: التقنيات
            # Participle (المتواجد، المستعجل), but not a family name such as المتولي.
            and not (word.startswith(("المت", "المست")) and not word.endswith("ي"))
        )

    def _plausible_name(self, word: str, strict: bool = True) -> bool:
        """Whether an unknown first word can be a name. Given names are checked before this.

        Rejected: everyday words, verbs (تتألم، اخبرتني، تواصلت), attached prepositions
        (بحجة، بالمواعيد، لاعادة), participles and adjectives (مستعجل، المتواجد), adverbs
        (حاليا) and plural adjectives (متعاونين). A word with "ال" alone is taken only as a
        family name ending in "ي" (الدكتور القحطاني). ``strict=False`` is used for signatures,
        where family names that look like participles are common (مزاري، مختاري).
        """
        if len(word) < 2 or self._common(word):
            return False
        if word.startswith("ال"):
            return word.endswith("ي") and self._family_name(word)
        n = len(word)
        if n >= 4 and word.endswith(_AR_VERB_ENDINGS):
            return False
        if word.startswith(("يت", "تت", "نت", "است", "مت", "مست")):
            return False
        if not strict:
            return True
        if word[0] in _AR_PREPOSITIONS and (word[1:3] == "ال" or (n >= 4 and word[1] in "امت")):
            return False
        if (
            n >= 4
            and word[0] in _AR_IMPERFECT
            and not (n >= 5 and word[0] in "يتن" and word.endswith("اء"))
        ):
            return False  # a female name ending in "اء" is not a verb: تيماء
        if n >= 4 and word.startswith(("بي", "بت", "بن")):
            return False  # Egyptian and Levantine present tense: بيشرح، بتيجي
        if n >= 5 and word.startswith(("هي", "هت", "هن", "حي", "حت", "حن")):
            return False  # Egyptian future tense: هيكتب، حيشوف
        if n >= 5 and word.endswith("الي"):
            return False  # dialect verb with "to me": حكالي، سوالي، عطالي
        if n >= 5 and word[0] == "م":
            return False  # participle or place noun: مستعجل، مشغول، موجود
        # Adverb or plural adjective: حاليا، شخصيا، متعاونين.
        return not (n >= 5 and word.endswith(("يا", "ين", "ون")))

    def _continues_name(self, word: str) -> bool:
        """Whether a word after the first name word still belongs to the name."""
        if word in AR_NAME_CONNECTORS or word in self.known_names:
            return True
        return self._family_name(word)  # "الدكتورة سارة الجديدة": the name is "سارة"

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

    def _evidence(self, words: list[tuple[int, int, str]]) -> float:
        parts = [w for _, _, w in words if w not in AR_NAME_CONNECTORS]
        if any(w in self.known_names and w not in self.ambiguous_names for w in parts):
            return self.known_score
        if len(words) > 1 or words[0][2] in self.ambiguous_names:
            return self.ambiguous_score  # "منير", or an unknown word with a family name
        return self.score

    # -- spans ----------------------------------------------------------------------------

    def _name_after(
        self, data: AnalysisInput, pos: int, mode: str = "title"
    ) -> tuple[int, int, float] | None:
        """The name starting after ``pos``. ``mode`` is the kind of trigger before it:
        "title", "strong", "label" (on a form), "weak", "coordinated" (after "و"/"او") or
        "signature"."""
        text = data.folded  # same offsets as data.text: fold() keeps the length
        start = pos
        strong = mode in ("strong", "label")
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
            if not words and word in self.skip_words and skipped < 2 and mode != "coordinated":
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
            if not words:
                known = word in self.known_names
                if word.startswith("و") and not known:
                    break  # conjunction: "احترام المريض وخصوصيته", "زوجي وعياله"
                if self._is_described_by_al(word):
                    break  # "ورفضت الدكتورة البديلة": a description, not a name
                if word.startswith("لل") and not known:
                    break  # "لل…" (for the …) never starts a name: "الدكتور للكشف", "للاسف"
                if not (known or word in AR_NAME_CONNECTORS) and not (
                    self._plausible_name(word, strict=mode not in ("signature", "strong", "label"))
                ):
                    break  # "الدكتور بحجة", "الممرضة اخبرتني", "كان الطبيب مستعجل"
            elif not prev_connector and not (
                self._continues_name(word)
                # After "الاسم:" a family name without "ال" follows more often than a verb.
                or (mode == "label" and self._plausible_name(word))
                # A signature must close the text, so any name-like word may continue it.
                or (mode == "signature" and self._plausible_name(word, strict=False))
            ):
                break
            words.append((wm.start(), wm.end(), word))
            prev_connector = word in AR_NAME_CONNECTORS
            pos = wm.end()
        while words and words[-1][2] in AR_NAME_CONNECTORS:
            words.pop()
        if not words:
            return None
        first = words[0][2]
        if mode == "weak" and not self._starts_name_after_weak_title(words):
            return None
        if mode == "coordinated" and not (
            first in self.known_names or first in _AR_WEAK_TITLE_CONNECTORS
        ):
            return None
        score = self._evidence(words)
        if strong:
            score = max(score, self.strong_score)
        elif mode == "signature" and score == self.score:
            score = self.signature_score
        end = words[-1][1]
        colon = _AFTER_COLON.search(text, max(0, start - 4), start)
        if mode == "label" or (colon and first in self.known_names):
            end = self._end_of_value(data, end, self.max_words - len(words))
        return words[0][0], end, score

    def _end_of_value(self, data: AnalysisInput, end: int, room: int) -> int:
        """On a form, name-like words that close the value belong to the name:
        "الطبيب: عمر فاروق", but not "الطبيب: عمر يشرح بهدوء"."""
        text, stop = data.folded, end
        while m := _AR_NEXT_WORD.match(text, stop):
            word = m.group(1)
            if (
                word in self.title_words
                or self._stops_name(word, data.text[m.start(1) : m.end()], False)
                or not (self._continues_name(word) or self._plausible_name(word, strict=False))
            ):
                return stop if _AR_NEXT_LABEL.match(text, stop) else end
            if room == 0:
                return end
            stop = m.end()
            room -= 1
        return stop

    def _with_coordination(
        self, data: AnalysisInput, span: tuple[int, int, float]
    ) -> list[tuple[int, int, float]]:
        """A found name and the given names joined to it: "رهف او غالية", "جيني و ماريا"."""
        spans = [span]
        while len(spans) < 4 and (m := _AR_COORDINATION.match(data.folded, spans[-1][1])):
            nxt = self._name_after(data, m.end(), "coordinated")
            if nxt is None:
                break
            spans.append(nxt)
        return spans

    def _org_before(self, folded: str, pos: int) -> bool:
        """Whether a title at ``pos`` follows the start of an organization name ("مستشفى")."""
        return self._org_re is not None and bool(self._org_re.search(folded, max(0, pos - 80), pos))

    def _signatures(self, data: AnalysisInput) -> list[tuple[int, int, float]]:
        """A name that closes the text after "اخوكم" or "المريض من جدة"."""
        out = []
        for regex, needs_place in ((self._signature_re, False), (self._place_signature_re, True)):
            if regex is None:
                continue
            for m in regex.finditer(data.folded):
                pos = m.end()
                place = _AR_FROM_PLACE.match(data.folded, pos)
                if place:
                    pos = place.end()
                elif needs_place:
                    continue
                span = self._name_after(data, pos, "signature")
                if span and _AR_TEXT_END.match(data.folded, span[1]):
                    out.append(span)
        return out

    def _departments(self, data: AnalysisInput) -> list[tuple[int, int, float]]:
        """A given name before a department: "أسيل في قسم الاشعة"."""
        if self._department_re is None:
            return []
        out = []
        for m in self._department_re.finditer(data.folded):
            word = m.group(1)
            if (
                word in self.known_names
                and word not in self.ambiguous_names
                and not self._stops_name(word, data.text[m.start(1) : m.end(1)], False)
            ):
                out.append((m.start(1), m.end(1), self.ambiguous_score))
        return out

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        spans: list[tuple[int, int, float]] = []
        for regex, mode in (
            (self._title_re, "title"),
            (self._strong_re, "strong"),
            (self._weak_re, "weak"),
        ):
            if regex is None:
                continue
            for m in regex.finditer(data.folded):
                if m.group().strip() in self._org_honorifics and self._org_before(
                    data.folded, m.start()
                ):
                    continue  # "مستشفى الشيخ خليفة": part of a hospital name
                span = self._name_after(data, m.end(), mode)
                if span:
                    spans.extend(self._with_coordination(data, span))
        for m in _NAME_LABEL.finditer(data.folded):
            sure = m.group().rstrip().endswith((":", "："))
            span = self._name_after(data, m.end(), "label" if sure else "title")
            if span:
                spans.append(span)
        for m in _ROLE_BEFORE_ARABIC.finditer(data.folded):
            illness = data.text.startswith("MS", m.start())  # "مريض MS متعب"
            span = None if illness else self._name_after(data, m.end())
            if span:
                spans.append(span)
        for span in [*self._signatures(data), *self._departments(data)]:
            spans.extend(self._with_coordination(data, span))
        return [Detection("PERSON", s, e, score, self.name) for s, e, score in spans]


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
        given_names: Iterable[str] = (),
        arabic_titles: Iterable[str] = (),
        abbreviations: Iterable[str] = (),
    ) -> None:
        titles, strong_titles = list(titles), list(strong_titles)
        self.english_words = frozenset(english_words)
        self.given_names = frozenset(w.lower() for w in given_names)
        self.abbreviations = frozenset(abbreviations)
        arabic = _alternatives(
            v for t in arabic_titles for v in arabic_prefix_variants(fold(t).rstrip("./"))
        )
        self._arabic_title_re = (
            re.compile(
                rf"(?<![{_AR_LETTERS}])(?:{arabic})(?![{_AR_LETTERS}])"
                r"[ \t]*[./:]?[ \t]*(?=[a-z0-9])"
            )
            if arabic
            else None
        )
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
        self.strong_score = strong_score
        self._lowercase_re = _title_regex(lowercase_titles)

    def _cut_at_common_word(self, text: str, start: int, end: int) -> tuple[int, int] | None:
        """The part of a capitalised name before its first common word (none if it starts
        with one) or before the next title on a form: "Omar Saeed Doctor: Sara Ali". A word
        right after a connector stays: "Abd Allah"."""
        name_end = None
        prev_connector = False
        for tm in _EN_TOKEN.finditer(text, start, end):
            low = tm.group().lower()
            if not prev_connector and _en_word_in(tm.group(), self.common_words):
                break
            if name_end is None and low in _NEVER_NAMES:
                break  # "Name: Dr. Sara Ahmed": the name comes after its own title
            if name_end is not None and low in self.title_words and text.startswith(":", tm.end()):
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
                or _en_word_in(low, self.common_words)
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

    def _labelled_name(self, text: str, pos: int, sure: bool) -> tuple[int, int] | None:
        """A name in any case. Unless ``sure``, not a short form or only everyday words."""
        span = self._any_case_name_after(text, pos)
        if span is None or sure:
            return span
        if text[slice(*span)] in self.abbreviations:
            return None
        words = [m.group().lower().strip("'-") for m in _EN_TOKEN.finditer(text, *span)]
        if all(word in self.english_words and word not in self.given_names for word in words):
            return None
        return span

    def analyze(self, data: AnalysisInput) -> list[Detection]:
        out = []
        for regex, score in self._patterns:
            for m in regex.finditer(data.text):
                span = self._cut_at_common_word(data.text, m.start("name"), m.end("name"))
                if span:
                    out.append(Detection("PERSON", *span, score, self.name))
        for m in _NAME_LABEL.finditer(data.folded):
            sure = m.group().rstrip().endswith((":", "："))
            span = self._labelled_name(data.text, m.end(), sure)
            if span:
                out.append(Detection("PERSON", *span, self.strong_score, self.name))
        if self._arabic_title_re is not None:
            for m in self._arabic_title_re.finditer(data.folded):
                span = self._labelled_name(data.text, m.end(), False)
                if span:
                    out.append(Detection("PERSON", *span, self.lowercase_score, self.name))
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
