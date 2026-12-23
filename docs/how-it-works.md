# How Cloakix works

Cloakix is **not just regex**. It combines four detection methods, because each one
catches a different kind of identifier.

```
text
 │
 ├─ 1. Normalize      ٠٥٥١٢٣ → 055123, remove hidden characters and diacritics
 │                    (keeps a map back to the original character positions)
 │
 ├─ 2. Detect         a. Rules + validators   phones, IDs, cards, IBAN, email, dates
 │                    b. Context words        MRN, insurance, QID… ("رقم الملف 778812")
 │                    c. Name rules           after titles: "الدكتور خالد", "Dr. Sara"
 │                    d. NER models           names and places anywhere (optional)
 │                    e. Known values         values you pass in (patient name, MRN)
 │
 ├─ 3. Merge          cover overlapping identifiers with a single replacement
 │
 └─ 4. Replace        <PERSON_1>, <PHONE_1> … (or type / redact / mask / hash)
```

## 1. Normalization

Detection runs on a normalized copy of the text:

| Input | Becomes | Why |
|---|---|---|
| `٠٥٥١٢٣٤٥٦٧` (Arabic-Indic), `۰۳۰۰` (Persian) | `0551234567`, `0300` | Rules only need ASCII digits |
| zero-width / bidi control characters | removed | They can hide inside numbers |
| tatweel `ـ`, diacritics `ـَـُـِ` | removed | `مُحَمَّـــد` = `محمد` |
| Arabic presentation forms | regular letters | NFKC normalization |

Every normalized character remembers its original position, so masking is applied to the
**original** text and the output keeps the user's formatting.

Context words and titles are matched on a *folded* view: lower-case, and `أ/إ/آ → ا`,
`ى → ي`, `ة → ه`. Arabic keywords match as substrings, so attached prefixes and suffixes
still work: `ورقم ملفي` contains `رقم` and `ملف`.

## 2. Scoring

Every detection gets a score between 0 and 1. It is masked when the score reaches the
threshold (`score_threshold=0.5` by default).

| Evidence | Effect on score |
|---|---|
| Pattern match | base score, e.g. 0.3 for "10 digits starting with 1 or 2" |
| Validator passes (Luhn, mod-97, valid birth date…) | raised, e.g. to 0.85 |
| Validator fails | dropped |
| Context word nearby (`جوال`, `MRN`, `هوية`…) | + 0.35 to 0.6 |

Examples:

| Text | Result |
|---|---|
| `جوالي 0551234567` | Saudi mobile format (0.75) + context (+0.35) → **PHONE 1.0** |
| `رقم الملف 778812` | ID token (0.15) + MRN context (+0.6) → **MRN 0.75** |
| `55123456` alone | 8-digit local format (0.45) → not a phone, but caught by the long-number safety net → **ID_NUMBER 0.5** |
| `5512 3456`, `55 123 4567` | local format written in phone-style groups → **PHONE 0.55** (round amounts such as `3000-5000` and digit lists such as `1 2 3 … 10` are not) |
| `0 5 5 1 2 3 4 5 6 7` | digits typed one by one still form a Saudi mobile → **PHONE 0.75** |
| `appointment in 2026` | plain years are never IDs → nothing |

## 3. Names

- **Rules (always on):** a name that follows a title or introduction is detected without any
  model: `الدكتور`, `الممرضة`, `اسمي`, `Dr.`, `Mrs.`, `my name is` … A stop-word list
  avoids false hits such as `الدكتور كان ممتاز` ("the doctor was excellent").
  - In Arabic the word after a title must look like a name. A list of about 700 given names
    (Gulf, Egyptian, Levantine, Maghreb and expatriate staff names) is checked first. Other
    words are rejected when they look like verbs (`تتألم`, `اخبرتني`, `بيشرح`), carry an attached
    preposition (`بحجة`, `بالمواعيد`), or are participles, adverbs, numbers or common nouns
    (`المتواجد`, `حاليا`, `ثلاث`, `شكوى`).
  - Relatives and job nouns (`ابني`, `زوجتي`, `موظف`, `المشرفة`) count only before a given
    name: `ابني فهد` is a name, `ابني حاليا` is not.
  - Form labels count too: `Patient name: Sara Ali`, `اسم المريض: سارة`. In Word and PDF files
    the label can be [in another cell or line](documents.md#names-in-forms-and-tables). A list of
    everyday words keeps `Patient name: Unknown` unchanged.
  - Names joined by `و` or `او` (`رهف او غالية`), a given name before a department
    (`أسيل في قسم الأشعة`) and a sign-off at the end (`اخوكم من جدة …`) are found too.
  - Scores show the evidence: `0.85` for a known given name, `0.7` for a name that is also a
    word, `0.55` for one unknown word.
- **NER models (optional):** find names and places anywhere, even without a title.
  A person span inside a hospital name (`مستشفى الشيخ خليفة بن زايد`) becomes `ORGANIZATION`,
  and one after a royal title (`ولي العهد الأمير …`) becomes `PUBLIC_FIGURE`. A short lower-case
  Latin name inside Arabic text (`lina saleh`) is checked with capital letters added.
  - Arabic: [CAMeL-Lab/bert-base-arabic-camelbert-mix-ner](https://huggingface.co/CAMeL-Lab/bert-base-arabic-camelbert-mix-ner)
    (Apache-2.0, ~436 MB). It was trained on Arabic news text (ANERcorp), so accuracy on informal
    dialect may be lower.
  - English: [dslim/bert-base-NER](https://huggingface.co/dslim/bert-base-NER) (MIT, ~433 MB).
  - Both models tag some everyday words as people in informal text (`Allah`, `God`, `Im`, the
    `didn` of `didn't`) or let a name swallow the next adjective (`علي ممتاز`). Each language
    pack lists common words that are never names; a model detection made only of them is
    dropped, and they are trimmed from both ends of a person span (`علي ممتاز` → `علي`).

The [router](multilingual.md) splits adjacent scripts and uses phrases and spelling
to distinguish languages that share a script. Arabic and English have dedicated
models. An opt-in multilingual model handles six additional language packs.
Rules see the full normalized text.

Each process reuses live pipelines for a given model, revision and device. Startup
and inference use separate locks. A batch groups up to four documents and each
model call handles at most four runs at once. The tokenizer uses overlapping
windows with a 32-token stride overlap. Long runs also have an outer limit of
4,096 characters with overlap. Detected offsets are projected back to the input
before merging, including when several normalized letters came from one code point.

## 4. Merging

Different recognizers can match the same text. Cloakix joins touching pieces of the
same type. It also joins nearby parts of a name, location, organization or address.
When different types overlap, the replacement covers their combined span. A detector
that recognizes the entire span supplies its type, so an email containing a known
first name still receives an email tag. Ties go to the higher score, then type priority,
then the longer detection. These same tie breakers select the type for partial overlaps.

## 5. Replacing

| Operator | Output | Notes |
|---|---|---|
| `tag` (default) | `<PERSON_1>` | The same value gets the same number within one text |
| `type` | `<PERSON>` | |
| `redact` | `[REDACTED]` | |
| `mask` | `******4567`, `a****@mail.com` | Keeps the last 4 characters of numbers |
| `hash` | `<PERSON_3f9a1c2b7d4e>` | HMAC-SHA256 with your secret key: the same value gives the same token across calls, which is useful for joining rows in a database |

## Privacy notes

- Results contain only the type, position and score, never the original value, so they are
  safe to log.
- Detection is recall-first: when in doubt, Cloakix masks. Expect some over-masking of long
  numbers, and test on your own data before relying on it.
