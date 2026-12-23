"""English language pack."""

from __future__ import annotations

from importlib import resources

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

# Everyday words that are never names: function words, contraction pieces ("didn" and "t" of
# "didn't", "Im"), common verbs, adjectives and nouns of patient comments, hospital nouns that
# follow "doctor" or "nurse" ("the nurse station"), and religious words ("Allah", "God"). A name
# after a title stops at them ("the nurse didn't give", "Dr. Ahmed Was Rude"), and NER detections
# made of them are trimmed or dropped. Words that are also given names ("Joy", "Grace", "Hope")
# are left out on purpose.
COMMON_WORDS = """
a an the and or but so then than if as at by for from in into of on off onto to with without
about after before during until while is am are was were be been being has have had do does
did not no never very too also just really quite always still again only even who whom whose
which what when where why how that this these those there here he she they we i me my our
your his her their it its him them us you says told tells gave gives came come comes
went go goes saw sees see checked check treated treats helped helps explained explains asked
asks called calls examined examines arrived left ignored refused kept took takes made makes
wrote prescribed was's would can could should might must let lets please thanks
thank great good bad nice kind rude excellent amazing helpful friendly professional best worst
late early busy available assigned new old other another every each all any some one two
office clinic room station desk team staff appointment appointments visit visits department
ward call shift care practitioner assistant aide report reports note notes record records
today yesterday tomorrow tonight morning evening night week month year

t s m d ll re ve im ive youre hes shes theyre thats whats theres heres dont didnt doesnt isnt
wasnt werent arent cant couldnt wouldnt shouldnt wont havent hasnt hadnt didn doesn isn wasn
weren aren couldn wouldn shouldn haven hasn hadn mustn needn don won u ur pls plz thx ok okay
yes yeah yep nope hi hello dear sorry regards btw etc

because cause coz since although though however unless whether yet nor either neither both
much many more most less least few lot lots something anything nothing everything someone
anyone everyone nobody somebody anybody everybody myself yourself himself herself themselves
ourselves itself mine yours hers ours theirs over under above below between through across
against around behind beside near inside outside upon within along among via per ever
sometimes usually actually honestly seriously totally completely extremely highly especially
definitely absolutely unfortunately finally immediately soon later now ago almost enough
overall else instead such same own whole anyway maybe perhaps probably already often once
twice

give given giving show showed shown showing shows inform informed informing recommend
recommended recommends tell telling say saying ask asking wait waited waiting waits need
needed needs want wanted wants get got gotten getting gets make making take taking taken know
knew known knows think thought feel felt feeling find found keep keeping leave leaving bring
brought try tried trying help helping treat treating explain explaining examine examined
answer answered respond responded refuse ignore listen listened cared caring provide provided
receive received deal dealt handle handled solve solved fix fixed arrive coming going gone
seen look looked looking speak spoke spoken talk talked talking hear heard understand
understood appreciate appreciated thanked like liked loved hate hated complain complained
suffer suffered pay paid book booked cancel cancelled canceled change changed transfer
transferred admit admitted discharge discharged prescribe visited stay stayed start started
finish finished done doing happen happened become became seem seemed follow followed allow
allowed put use used work worked working serve served support supported improve improved
delay delayed forget forgot remember expected wish wished sleep slept died cried shouted
smiled welcomed assisted attended managed contacted replied requested offered ordered sent
written opened closed returned moved waste wasted spent

awesome perfect wonderful fantastic terrible horrible awful poor worse better polite impolite
unfriendly unhelpful unprofessional careless unhappy sad angry upset satisfied unsatisfied
dissatisfied disappointed disappointing slow fast quick short clean dirty ready responsible
respectful attentive knowledgeable experienced competent efficient smooth easy difficult hard
simple gentle humble calm cooperative supportive honest careful quiet noisy crowded
comfortable uncomfortable expensive cheap full empty sick ill tired thankful grateful lazy
useless pathetic disgusting unacceptable acceptable average normal fine

behavior behaviour attitude service services treatment experience time times hour hours
minute minutes days people patients family problem problems issue issues medicine medicines
medication medications pain result results food place management system quality level
process communication response information explanation attention respect thing things way
money parking surgery operation checkup feedback complaint complaints suggestion comment
comments doctors nurses receptionist receptionists security cleaner manager supervisor floor
bed beds blood sugar pressure fever children kids son daughter wife husband mother father mom
dad parents friend man woman men women monday tuesday wednesday thursday friday saturday
sunday

allah god lord prophet inshallah inshaallah insha mashallah mashaallah masha alhamdulillah
alhamdulilah hamdulillah subhanallah bismillah wallah wallahi amen jazakallah jazak
barakallah astaghfirullah yarab ya
""".split()

# Everyday words that are also given names. In lower case they are verbs ("the doctor said"),
# so they end a lowercase name after a title, and an NER detection of them is dropped only when
# it is written in lower case ("Dr. Said Al-Ghamdi" is still masked).
NAME_LIKE_WORDS = ["will", "may", "said"]

# Given names that are also English dictionary words. Common for nurses and staff in Gulf
# hospitals (Filipino, Indian, Arab): they stay names after a title even in lower case
# ("nurse joy", "dr sultan").
GIVEN_NAMES_EN = """
joy grace faith hope angel angela cherry rose rosa lily daisy ruby pearl jasmine honey sunny
precious lovely merry april june dawn ivy holly star sky summer crystal diamond princess prince
noble mark bill frank grant victor regina sultan hind amber jade jewel sweet charity patience
melody harmony joyce gay heaven
""".split()


def _load_english_words() -> frozenset[str]:
    """Lowercase English dictionary words (``data/en_words.txt``), minus given names."""
    text = resources.files("cloakix").joinpath("data/en_words.txt").read_text(encoding="utf-8")
    words = {w.strip() for w in text.splitlines() if w.strip() and not w.startswith("#")}
    return frozenset(words - set(GIVEN_NAMES_EN))


# Everyday English words. After a title, a lowercase word in this list is not a name
# ("the nurse missed my dose"), and a one-word model detection of it is dropped.
ENGLISH_WORDS = _load_english_words()

# Greetings and religious phrases in their many Latin spellings, and chat shorthand: never names.
# Matched against a whole lowercase word with apostrophes and hyphens removed.
NON_NAME_PATTERNS = [
    # assalam, asalamu (bare "salam" is also a given name, so it is not listed)
    r"a+s+a+la+m+[uoa]?",
    # assalamualaikum, salamualaikum, walaikum, alaikumussalam
    r"(a?s+)?(sa+la+m+[uoa]?)?(wa)?[ae]?l+[aei]+[iy]?k+[uo]?m+([uo]s+sa+la+m+)?",
    r"[ae]?l?h[aeu]m+d+[uoe]?l+[iea]?l+a+h+",  # alhamdulillah, alhumdulillah, hamdulillah
    r"in+sh?a+a?l+a+h*",  # inshallah, insha'allah, inshalla
    r"ma+sh?a+a?l+a+h*",  # mashallah, masha'allah
    r"ja+za+k[aiu]?(mu)?l+a+h+u?",  # jazakallah, jazakumullah
    r"s[uo]bh?a+na+l+a+h+",  # subhanallah
    r"a?st[ae]g?h?f[ie]r+u?l+a+h+",  # astaghfirullah
    r"b[ie]s?m[ie]l+a+h+",  # bismillah
    r"kh[ae][iy]r(an)?|khe+r",  # (jazakallah) khair
    r"almighty|sh[uo]?k[uo]?ran|yal+a+h?|iam",  # shukran, shokran, yalla, "iam" (I am)
    r"v+e*r*y*go+d+|vgud|gud|gd|nyc|thnx|thnks|tnx",  # vgood, verygood, gud
]

# Words that end a lowercase name after a title.
NAME_STOPWORDS = [*COMMON_WORDS, *NAME_LIKE_WORDS]
# What a form asks for after "Patient" or "Doctor". Never a name: "Patient ID", "Nurse name".
FORM_WORDS = """
name names id ids status age address phone mobile telephone number numbers no file code gender sex
date dob birth email nationality contact type group category history details data form insurance
policy passport iqama mrn identification title initials unknown anonymous
""".split()
# Titles in mixed text, before a name in English letters: "الدكتور Ahmed".
ARABIC_TITLES = """
الدكتور الدكتورة دكتور دكتورة د. الطبيب الطبيبة الممرض الممرضة ممرض ممرضة الأستاذ الأستاذة السيد
السيدة المهندس المهندسة
""".split()
# Short forms that follow these titles and are not names: "دكتور ENT", "الطبيب GP".
ABBREVIATIONS = """
AC ADHD BMI BP CBC CCU CEO CFO CPR CT DM DNA DVT ECG ED EEG EKG ENT ER GP GYN HIV HR ICU ID IPD IT
IV IVF KSA LAB MD MRI MRN NICU OB OBGYN OK OPD OR OT PCR PDF PICU PT RN SMS TB TV UAE UK USA USG UTI
VIP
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
    # Gulf health apps, ministries, authorities and insurers (organizations, not people).
    "Sehaty",
    "Seha",
    "Wasfaty",
    "Wasfati",
    "Mawid",
    "Mawed",
    "Nafis",
    "NPHIES",
    "NUPCO",
    "MOH",
    "MOHAP",
    "DHA",
    "DOH",
    "EHS",
    "SCFHS",
    "Bupa",
    "Tawuniya",
    "MedGulf",
    "Malath",
    "Takaful",
    "Daman",
    "Thiqa",
    "AXA",
]


def _recognizers() -> list[Recognizer]:
    return [
        EnglishTitleNameRecognizer(
            TITLES,
            STRONG_TITLES,
            stopwords=NAME_STOPWORDS,
            lowercase_titles=LOWERCASE_TITLES,
            common_words=[*COMMON_WORDS, *FORM_WORDS],
            english_words=ENGLISH_WORDS,
            given_names=GIVEN_NAMES_EN,
            arabic_titles=ARABIC_TITLES,
            abbreviations=ABBREVIATIONS,
        )
    ]


PACK = LanguagePack(
    code="en",
    name="English",
    context=CONTEXT,
    recognizers=_recognizers,
    ner_model=NER_MODEL,
    ner_ignore=NER_IGNORE,
    ner_common_words=COMMON_WORDS,
    ner_name_like_words=NAME_LIKE_WORDS,
    ner_vocabulary=ENGLISH_WORDS,
    ner_non_name_patterns=NON_NAME_PATTERNS,
    ner_restore_case=True,
)
