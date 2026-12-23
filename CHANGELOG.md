# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/).

## [0.3.2] - 2026-12-23

### Added
- PDFs saved from Word or a browser now work, with tables, columns, headers,
  Arabic text and two-language forms. Values that continue on the next line
  are masked on both lines. Text that cannot be seen is left out and pictures
  become `[PICTURE REMOVED]`. See [what works](docs/documents.md#pdf-and-opt-in-ocr).
- Word files keep headers and footers, page numbers, several sections, merged
  and nested tables, text boxes, footnotes and endnotes.
- More names on forms are found without the AI models: after labels in two
  languages, after a label in the other language (`Patient name: سارة علي`)
  and after `الاسم:`. In Word and PDF files the label can also stand beside
  the name, above it or on top of its column.
- A refused file comes with a plain reason in the playground, on the command
  line and in `DocumentError.message`. The fixed error codes are unchanged.

### Fixed
- A date after words such as `appointment`, `file number` or `رقم الملف` is
  labelled as a date, not as a record or reference number.
- Form labels such as `Patient Name` stay readable, and `Patient Name: Unknown`
  is no longer masked.
- A family name such as `فاروق` or `فايز` after a labelled first name is masked
  with it.

### Changed
- PDF pages up to A2 are accepted.
- The `pdf` extra needs pypdf 7 and no longer installs ReportLab.

## [0.3.1] - 2026-12-23

### Changed
- `cloakix file`, `cloakix batch` and the playground name the install command
  when the Word, Excel or PDF packages are missing. `cloakix file --ner` does
  the same for the model packages.
- The README lists an install command for each feature, says where masked
  copies are saved, reports accuracy with and without the AI models and keeps
  Arabic examples right-to-left on PyPI.

## [0.3.0] - 2026-12-21

### Security
- API: check the key before reading the request body, limit the body size
  (HTTP 413) and refuse to listen beyond localhost without `CLOAKIX_API_KEY`
  unless `--allow-no-key` is passed.
- Office: refuse ZIP compression methods without output limits and read each
  part only up to its declared size. Limit cell text expanded from shared
  strings and scan each repeated string once.
- Excel: read rows beyond an under-reported sheet dimension and refuse rows
  stored out of order instead of skipping cells.
- Word: skip table rows deleted with tracked changes, keep runs explicitly
  marked visible and read nested header and footer paragraphs once.
- PDF: limit decompressed page content per file. Never run `tesseract` from
  the current folder. `CLOAKIX_TESSERACT` selects the program by absolute path.
- Keep parser warnings that can quote document content out of the console.
- Require Python 3.11+ for the model and framework extras to avoid the
  affected Python 3.10 versions of filelock and orjson. Core rules remain
  available on 3.10. Use a fresh environment when upgrading.
- Keep weights-only model loading enabled and limit PyTorch to versions
  before 2.16 while the Arabic checkpoint uses the older format.
- Build the API image in stages. Run as UID 65532 without a shell, package
  tools or SQLite. Keep the encrypted vault on a full Python installation.

### Added
- Optional [Excel, Word and PDF copies](docs/documents.md) with local OCR for
  seven languages and preservation of supported formatting. Unsupported
  structures can cause a file to be rejected.
- `cloakix batch` for bounded directory processing with aggregate reporting
  and optional `--ner`, `--multilingual-ner` and `--domains`.
- A [loopback playground](docs/phase-4-validation.md#local-playground) with
  local AI and rules, model status, eight synthetic language examples,
  20 selectable categories, per-category counts, document drag and drop,
  side-by-side text previews, batch progress and individual or ZIP downloads.
- Offline release rehearsal, package inventory and document CI checks.

### Changed
- GitHub CI runs only when started by hand. `scripts/check.py` runs the same
  checks locally, and `.githooks/pre-push` can run them before every push.
- The README installs from PyPI and shows the API key in the Docker example.

## [0.2.0] - 2026-12-16

### Added
- [Local file masking](docs/documents.md) through `cloakix file` and
  `cloakix.documents.mask_file`. Supports streaming TXT, CSV and JSON Lines,
  bounded JSON, selection by column or path and optional file-local pseudonyms.
- Experimental [text gateway](docs/gateway.md) with directional policies, a local
  echo provider, authenticated HTTP routes and optional one-time restoration.
  Encrypted SQLite storage, HTTP provider adapters and framework wrappers are opt-in.
- Optional [placeholder preservation](docs/gateway.md#require-placeholder-preservation)
  rejects replies that omit, duplicate or reorder placeholders before restoration.
- A [local Ollama check](benchmarks/ollama_gateway.py) for eight language examples
  and four multi-value cases. Ollama sampling adapts to reversible placeholders.
  The gateway allows extra read time for local Ollama startup and masks email
  addresses with single-label domains in prompts and replies.
- A [Phase 2 privacy review](docs/phase-2-privacy-review.md) and regression checks
  for internationalized email, credential labels, tenant limits, cancellation,
  encrypted store integrity, strict JSON handling and framework state.
- New entity type `PUBLIC_FIGURE` for a name after a royal title (`ولي العهد الأمير …`,
  `الملك …`, `سمو …`). It is masked by default; add it to `keep` to leave it.
- Arabic names after job nouns (`موظف`, `الأخصائية`, `المشرفة`, `الصيدلي`, `الأخت`),
  names joined by `و` or `او`, a given name before a department (`… في قسم الأشعة`) and
  sign-offs at the end of a text (`اخوكم من … الاسم`, `المريض من جدة …`).
- A lower-case Latin name inside Arabic text (`lina saleh`) is checked by the English model
  with capital letters added. It must score 0.9 or more and contain no dictionary word.
- [Arabic name benchmark](benchmarks/NAMES_AR.md): 146 synthetic sentences with
  per-recognizer precision and recall, and regression tests for each reported case.

### Changed
- The README demo now shows the whole project: Arabic and English, six opt-in
  languages, file masking, the gateway and the REST API. `scripts/render_demo.py`
  builds it from real Cloakix output. The README lists the opt-in packs, the
  shared model and the benchmarks.
- Arabic name rules now give a score that shows the evidence: `0.85` for a known given name,
  `0.7` for a name that is also a word (`منير`) or a longer unknown name, `0.55` for one
  unknown word after a title. Before, every title match scored `0.65`.
- Relatives (`ابني`, `زوجتي`, `والدتي`, `أخوي`…) count only before a given name, like
  `المريض`. `ابني حاليا في العناية` and `زوجي قادم` no longer mask a word.
- `مستشفى الدكتور …` still masks the doctor as a person; only honorifics such as `الشيخ`
  after `مستشفى`, `مدينة`, `مجمع`, `مركز` or `مجموعة` are part of the hospital name.

### Fixed
- Arabic title rule over-masking on colloquial hospital feedback. The word after a title must
  now look like a name: a list of about 700 given names is checked first, then verbs
  (`تتألم`, `اخبرتني`, `تنادي`, `بيشرح`, `هيكتب`, `حكالي`), attached prepositions (`بحجة`,
  `بالمواعيد`), participles and adjectives (`المتواجد`, `مستعجل`, `الأخير`), adverbs
  (`حاليا`, `مباشرة`), numbers (`ثلاث`) and common nouns (`شكوى`, `اجازة`, `تقرير`) are
  rejected. On a new synthetic set the rule's precision rose from 0.62 to 1.00 and its
  recall from 0.66 to 0.82 ([details](benchmarks/NAMES_AR.md)).
- `تنادي علي الرقم` no longer grows a name from `علي` into the next word.
- The Arabic model no longer extends a hospital name into the next word
  (`… بن زايد التقنيات`). A person span inside `مستشفى الشيخ …` becomes `ORGANIZATION`.

## [0.1.7] - 2026-10-21

### Fixed
- Arabic words after a title that are not names, found by reviewing real patient comments
  (the title rule had taken about 2,300 of 11,900 such words as names):
  - An "ال…ة" word right after a title, or after a first name, is a description:
    `ورفضت الدكتورة البديلة` (the substitute), `الجديدة`, `المناوبة`. Women's names do not take
    "ال"; known names such as `الجوهرة` still count, and family names such as `القحطاني` too.
  - A word starting with "لل" never starts a name (`الدكتور للكشف`, `للاسف`).
  - New stop words: descriptions and ordinals (`اخر`, `ثانية`, `مختص`, `الفاضل`), specialties and
    departments (`اسنان`, `التخدير`, `المختبر`, `التطعيم`, `الفرز`), nationalities (`السوداني`,
    `المصري`, `الهندي`), roles (`المشرف`, `الصيدلي`) and more small words and verbs (`ان`, `يقول`,
    `رفضت`, `طلبت`, `بخصوص`, `اثناء`). The NER filter trims and drops them too.

## [0.1.6] - 2026-10-21

### Fixed
- English over-masking found on real patient comments:
  - After a lowercase title (`dr`, `nurse`, `mr`...) a lowercase English dictionary word is no
    longer taken as a name: `the nurse missed my dose` was masking `missed`. The dictionary is
    the lowercase vocabulary of BERT base cased (`src/cloakix/data/en_words.txt`, 12.8K words,
    rebuilt with `scripts/build_en_words.py`), minus given names that are also words (`joy`,
    `grace`, `faith`, `angel`, `sultan`, `hind`...), so `thanks dr ahmed`, `nurse joy` and
    `dr sultan` are still masked.
  - Greetings and religious phrases in their Latin spellings are never names
    (`Assalamualaikum`, `Alhumdulillah`, `jazakallah khair`, `Almighty`, `Shokran`), nor chat
    shorthand (`Vgood`, `gud`, `iam`). Bare `Salam` is not listed: it is also a given name.
  - Gulf health apps, ministries and insurers are not people: `Wasfaty`, `Sehaty`, `MOH`,
    `DHA`, `DOH`, `Bupa`, `Tawuniya`, `MedGulf`, `Daman`, `Thiqa`...
  - A one-word English model detection of a dictionary word is dropped when it is lower case or
    the model is less than 90% sure (`Missed appointment twice`); a comment that is a single
    word is not masked when the model is less than 80% sure (`Vgood`), while a confident lone
    name (`Ahmed`) still is.

## [0.1.5] - 2026-10-20

### Fixed
- English everyday words are no longer masked as names. After a lowercase title the rules took
  the next word whatever it was (`the nurse didn't give` masked `didn't give`, `doctor
  recommended surgery` masked `recommended surgery`), and the English model tags words such as
  `Allah`, `God`, `Inshallah` or the `Im` of `Im Ahmed` as people. A new `COMMON_WORDS` list in
  the English pack (function words, contraction pieces such as `didn`/`doesn`/`t`/`Im`, common
  verbs, adjectives and nouns of patient comments, religious words) now ends a name after a
  title, and a capitalised name stops at it too (`The Doctor Was Rude` → nothing,
  `Dr. Ahmed Was Rude` → `Ahmed`). Names are still masked: `thanks dr ahmed`, `nurse fatma`,
  `Dr. Sara Al-Qahtani`, `Dr. Said Al-Ghamdi`, `Abd Allah Saeed`. Words that are also given
  names (`Joy`, `Grace`) are not in the list; `will`, `may` and `said` count as common words
  only in lower case.
- NER detections made only of common words, ignored words and single letters are dropped, and
  common words are trimmed from both ends of a model's person span. The Arabic model tagged
  `الدكتور علي ممتاز` as `علي ممتاز`, so the comment lost its praise; now only `علي` is masked
  (also `وليد ممتاز`, `نورة زينة`, `نورة سيئة`). The Arabic list is the title-rule stop words
  plus new opinion and religious words (`خلوق`, `وايد`, `متميز`, `ماشاءالله`…), without words
  spelled like a known name (`لطيفة`); `على` is trimmed but the name `علي` is not. A word after
  a connector stays (`عبد الله`, `Abd Allah`).
- Phone numbers typed digit by digit (`0 5 5 1 2 3 4 5 6 7`) are masked: a number may now span
  up to 15 digits in any number of groups (it was 6 groups).
- Local numbers without a prefix are masked as PHONE when written in phone-style groups
  (`5512 3456`, `5512-3456`, `55 12 34 56`), which is how 8-digit numbers are written in Qatar,
  Kuwait, Bahrain and Oman. Saudi and UAE mobiles written without their 0 (`55 123 4567`,
  `55123 4567`) are recognised too. Written in one piece (`55123456`) they stay ID_NUMBER
  unless a context word is near. Round amounts (`3000-5000 ريال`), lists of digits
  (`1 2 3 4 5 6 7 8 9 10`), spaced dates (`30 12 2025`) and doses (`1000.5`, `2 x 500mg`) are
  not phones.

### Added
- `LanguagePack.ner_common_words` and `ner_name_like_words`;
  `TransformersNerRecognizer(common_words=..., name_like_words=...)`;
  `EnglishTitleNameRecognizer(common_words=...)`; `normalize.fold_keep_maqsura()`.

## [0.1.4] - 2026-10-20

### Fixed
- `المريض`, `المريضة`, `مريض` and `مريضة` no longer mask the next ordinary word as a name.
  They are now weak titles: only a common given name (or `ابو`/`عبد`) after them is taken by
  the rules, and other names there are left to the NER model. `يتركون المريض بدون اهتمام`,
  `احترام المريض وخصوصيته` and `المريض متعب جدا` stay unchanged; `المريضة نورة طاحت` still
  masks `نورة`. Given names that are also adjectives (`متعب`, `سعيد`) need a second name part
  after a weak title (`المريض سعيد الغامدي`).
- Function words (`بدون`, `حتى`, `عشان`, `الحين`…) and contact or record words with attached
  pronouns (`جوالي`, `رقمه`, `ملفي`, `هاتفي`, `موبايلي`…) never start a name after any title:
  `للمريض جوالي 0551234567` masks only the phone number.
- A word starting with the conjunction `و` after a title is no longer taken as a name unless it
  is a known one (`وليد`, `وفاء`): `زوجي وعياله تعبوا` stays unchanged.
- The rules now find the name `علي` after a title. The stop word `على` (on) folded to `علي`,
  so `الدكتور علي ممتاز` found nothing and `اسم المريض محمد علي` found only `محمد`. A stop word
  that folds onto a known name only through `ى`→`ي` is now matched on its own spelling:
  `الدكتور على طول ما يرد` stays unchanged. Trade-off: a comment that spells the preposition
  `علي` gets it masked, and the name spelled `على` is left to the NER model.
- `لطيفة` (kind, or the name Latifa) stays an adjective after a title, because praise such as
  `الممرضة لطيفة جدا` is far more common in patient comments. It is a name right after a
  strong title (`اسمها لطيفة`, `اسم المريضة لطيفة`).

## [0.1.3] - 2026-10-20

### Fixed
- Lowercase and Arabizi names after titles are now masked: `thanks dr ahmed`,
  `nurse fatma`, `dr 5aled`. Ordinary words after a title are not (`the nurse station`).
- Arabic names after titles no longer swallow the following verb: `ابني فهد تعب كثير` now
  masks only `فهد`. Later words join a name only if they are a family name (`ال…`), a
  connector (`بن`, `عبد`) or a common given name (`محمد صالح`).

## [0.1.2] - 2026-10-15

### Security
- Hostile inputs such as `1-1-1-…` or `a/a/a/…` (20,000 characters) took 5–7 s because of
  quadratic regex backtracking; they now take about 0.1 s. Overlap resolution is also
  O(n log n), so texts with thousands of identifiers stay fast.
- API validation errors (HTTP 422) no longer echo the submitted text, which could contain
  personal data.
- API `known` values are limited (200 values, 200 characters each, real identifier types
  only); known values are matched in one pass per type.
- Loading a model no longer starts a background download of an unmerged, auto-converted
  weights file from the Hugging Face Hub; only the pinned revision is downloaded.
- A non-ASCII `X-API-Key` header now returns 401 instead of a server error.
- Words longer than 64 characters (URLs, long IDs, hostile input) are no longer sent to the
  NER models, which took ~10 s for a 20,000-character run; the rules still check them.
- Batch requests are limited to 100,000 characters in total (`CLOAKIX_MAX_BATCH_CHARS`).

### Added
- `licenses/` folder with the full license texts of the two NER models; the Docker image,
  which includes the models, now ships these texts.

## [0.1.1] - 2026-10-14

### Added
- City gazetteer for the GCC and Egypt (Arabic and English spellings, attached Arabic prefixes
  such as `بجدة` / `للرياض`), so cities the NER model misses are still masked as `LOCATION`.
- Emirates IDs written in the dashed format are masked even when the check digit is mistyped.

### Fixed
- NER false positives: labels and common words such as `Iqama`, `ER`, `Emirates`, `الملك` or
  `مستشفى` are no longer masked on their own. The ID or name next to them still is.
- Hijri dates: the tatweel in `هـ` is now masked with the date instead of being left behind.
- Hijri years (13xx/14xx) next to a keyword are no longer taken as reference numbers.

### Changed
- README rewritten for general use (support, banking, government, HR, healthcare) with a
  recorded GIF demo, an "Under the hood" section and performance numbers.
- Usage, API and identifier details moved to `docs/usage.md`, `docs/api.md` and `docs/entities.md`.

## [0.1.0] - 2026-10-13

### Added
- `Masker` with `mask()`, `analyze()` and `mask_batch()` for Arabic, English and mixed text.
- Text normalization: Arabic-Indic/Persian digits, hidden Unicode characters, diacritics,
  with offsets mapped back to the original text.
- Region packs for Saudi Arabia, UAE, Qatar, Kuwait, Bahrain, Oman and Egypt:
  phone numbers and national IDs (with check-digit or structure validation).
- Healthcare domain pack: MRN and insurance numbers detected from context words.
- General recognizers: email, URL, IP, payment card (Luhn), IBAN (mod-97), passport,
  bank account, reference numbers, P.O. Box, social handles, Gregorian and Hijri dates,
  and a catch-all for long numbers.
- Rule-based name detection after titles and introductions (Arabic and English).
- Optional NER models (CAMeLBERT-Mix NER for Arabic, BERT-base NER for English),
  pinned to exact revisions.
- Known-values masking (pass a patient's name/MRN from your database).
- Operators: `tag`, `type`, `redact`, `mask`, `hash` (HMAC-SHA256).
- REST API (`/v1/mask`, `/v1/mask/batch`, `/v1/analyze`, `/v1/entities`, `/health`)
  with optional API key, CLI and Dockerfile.
