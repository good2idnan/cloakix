import pytest

from cloakix import Masker

from conftest import found, make_iban, make_luhn

# --- phones -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "phone",
    [
        "0551234567",
        "055 123 4567",
        "055-123-4567",
        "+966 55 123 4567",
        "00966551234567",
        "+971 50 123 4567",
        "0501234567",
        "01012345678",
        "+20 100 123 4567",
        "+974 5512 3456",
        "+965 9876 5432",
        "+973 3312 3456",
        "+968 9123 4567",
    ],
)
def test_phone_formats(masker: Masker, phone: str) -> None:
    assert found(masker, f"my number {phone} thanks") == [("PHONE", phone)]


def test_phone_with_arabic_indic_digits(masker: Masker) -> None:
    assert found(masker, "جوالي ٠٥٥١٢٣٤٥٦٧") == [("PHONE", "٠٥٥١٢٣٤٥٦٧")]


def test_eight_digit_local_number_needs_context(masker: Masker) -> None:
    assert found(masker, "واتساب 55123456") == [("PHONE", "55123456")]


def test_date_is_not_a_phone(masker: Masker) -> None:
    assert found(masker, "visit 30-05-2026") == [("DATE", "30-05-2026")]


# --- national IDs -------------------------------------------------------------------------


def test_saudi_national_id_and_iqama(masker: Masker) -> None:
    nid, iqama = make_luhn("101234567"), make_luhn("201234567")
    text = f"رقم الهوية {nid} والإقامة {iqama}"
    assert found(masker, text) == [("NATIONAL_ID", nid), ("NATIONAL_ID", iqama)]


def test_emirates_id_with_dashes(masker: Masker) -> None:
    eid = make_luhn("78419901234567")
    formatted = f"{eid[:3]}-{eid[3:7]}-{eid[7:14]}-{eid[14]}"
    assert found(masker, f"Emirates ID {formatted}") == [("NATIONAL_ID", formatted)]


def test_emirates_id_with_wrong_check_digit_is_still_masked(masker: Masker) -> None:
    eid = make_luhn("78419901234567")
    typo = eid[:-1] + str((int(eid[-1]) + 1) % 10)
    formatted = f"{typo[:3]}-{typo[3:7]}-{typo[7:14]}-{typo[14]}"
    assert found(masker, f"رقم الهوية {formatted}") == [("NATIONAL_ID", formatted)]


def test_egypt_national_id(masker: Masker) -> None:
    assert found(masker, "الرقم القومي 29001010112345") == [("NATIONAL_ID", "29001010112345")]


def test_qatar_qid_with_context(masker: Masker) -> None:
    assert found(masker, "QID 28463412345") == [("NATIONAL_ID", "28463412345")]


# --- healthcare ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, value",
    [
        ("رقم الملف 778812", "778812"),
        ("ورقم ملفي 778812", "778812"),
        ("MRN: A-55821", "A-55821"),
        ("my file no is 99812", "99812"),
        ("patient id MR123456", "MR123456"),
    ],
)
def test_mrn_by_context(masker: Masker, text: str, value: str) -> None:
    assert found(masker, text) == [("MRN", value)]


def test_insurance_number(masker: Masker) -> None:
    assert found(masker, "رقم التأمين 55-12345678") == [("INSURANCE_NUMBER", "55-12345678")]


def test_unlabelled_long_number_is_caught_by_safety_net(masker: Masker) -> None:
    assert found(masker, "please check 9938271 again") == [("ID_NUMBER", "9938271")]


def test_year_is_not_an_id(masker: Masker) -> None:
    assert found(masker, "appointment in 2026 was late") == []


# --- financial & contact ------------------------------------------------------------------


def test_credit_card(masker: Masker) -> None:
    assert found(masker, "card 4111 1111 1111 1111") == [("CREDIT_CARD", "4111 1111 1111 1111")]


def test_iban_grouped_and_followed_by_words(masker: Masker) -> None:
    iban = make_iban("SA", "80000000608010167519")
    grouped = " ".join(iban[i : i + 4] for i in range(0, len(iban), 4))
    assert found(masker, f"IBAN {grouped} please") == [("IBAN", grouped)]


def test_email_url_ip_handle(masker: Masker) -> None:
    text = "mail khalid.h@gmail.com, see https://example.com/p?id=1 from 10.0.0.12 @khalid_99"
    assert found(masker, text) == [
        ("EMAIL", "khalid.h@gmail.com"),
        ("URL", "https://example.com/p?id=1"),
        ("IP_ADDRESS", "10.0.0.12"),
        ("SOCIAL_HANDLE", "@khalid_99"),
    ]


def test_dates(masker: Masker) -> None:
    text = "زرت في 5 مارس 2026 ثم 12/04/2026 و 3 رمضان 1447 هـ"
    assert [t for t, _ in found(masker, text)] == ["DATE", "DATE", "DATE"]


def test_po_box(masker: Masker) -> None:
    assert found(masker, "ص.ب 12345 الرياض") == [("ADDRESS", "ص.ب 12345"), ("LOCATION", "الرياض")]


# --- names (rules) ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, name",
    [
        ("الدكتور خالد الحربي كان ممتاز", "خالد الحربي"),
        ("شكرا للدكتورة نورة", "نورة"),
        ("الدكتور الاستشاري خالد العمري ممتاز", "خالد العمري"),
        ("اسمي عبد الله بن سعيد", "عبد الله بن سعيد"),
        ("Dr. Sara Al-Qahtani was great", "Sara Al-Qahtani"),
        ("my name is Omar Farouk", "Omar Farouk"),
    ],
)
def test_names_after_titles(masker: Masker, text: str, name: str) -> None:
    assert found(masker, text) == [("PERSON", name)]


def test_title_followed_by_ordinary_word_is_not_a_name(masker: Masker) -> None:
    assert found(masker, "الدكتور كان ممتاز جدا") == []
    assert found(masker, "the doctor was great") == []


def test_two_titles_give_two_names(masker: Masker) -> None:
    assert found(masker, "شكرا للدكتور عبد الله القحطاني والدكتورة نورة") == [
        ("PERSON", "عبد الله القحطاني"),
        ("PERSON", "نورة"),
    ]


# --- cities (gazetteer, no model needed) --------------------------------------------------


@pytest.mark.parametrize(
    "text, city",
    [
        ("الدكتور ما شافني في فرع جدة", "جدة"),
        ("ساكن بجدة من سنتين", "جدة"),
        ("رحت للرياض أمس", "رياض"),
        ("حجزت في الإسكندرية", "الإسكندرية"),
        ("The branch in Al Khobar was clean", "Al Khobar"),
        ("I flew from Cairo", "Cairo"),
    ],
)
def test_city_names(masker: Masker, text: str, city: str) -> None:
    assert found(masker, text) == [("LOCATION", city)]


def test_common_words_are_not_cities(masker: Masker) -> None:
    assert found(masker, "العين حمراء والخبر وصلني متأخر") == []
    assert found(masker, "There was hail outside") == []


# --- invisible characters around a value ---------------------------------------------------


def test_hijri_date_masks_the_whole_marker(masker: Masker) -> None:
    text = "الموعد 12 رمضان 1447 هـ تأجل"
    assert masker.mask(text).text == "الموعد <DATE_1> تأجل"


# --- names: lowercase, Arabizi and name boundaries (0.1.3) --------------------------------


@pytest.mark.parametrize(
    "text, names",
    [
        ("thanks dr ahmed and nurse fatma", ["ahmed", "fatma"]),
        ("dr 5aled was rude", ["5aled"]),
        ("my son ahmed was sick", ["ahmed"]),
        ("dr mohammed al harbi", ["mohammed al harbi"]),
    ],
)
def test_lowercase_and_arabizi_names_after_titles(
    masker: Masker, text: str, names: list[str]
) -> None:
    assert found(masker, text) == [("PERSON", n) for n in names]


@pytest.mark.parametrize(
    "text",
    ["the nurse station was dirty", "my doctor appointment was late", "the doctor was nice"],
)
def test_words_after_titles_that_are_not_names(masker: Masker, text: str) -> None:
    assert found(masker, text) == []


@pytest.mark.parametrize(
    "text, name",
    [
        ("ابني فهد تعب كثير", "فهد"),
        ("أخوي سعد راح المستشفى", "سعد"),
        ("زوجتي نورة مرضت", "نورة"),
        ("الدكتور محمد صالح ممتاز", "محمد صالح"),
        ("الدكتور خالد الحربي كان ممتاز", "خالد الحربي"),
    ],
)
def test_arabic_name_stops_before_verbs(masker: Masker, text: str, name: str) -> None:
    assert found(masker, text) == [("PERSON", name)]


def test_verb_after_relative_is_not_a_name(masker: Masker) -> None:
    assert found(masker, "ابني تعب كثير") == []


# --- names: weak titles such as "المريض" (0.1.4) ------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "يتركون المريض بدون اهتمام",
        "احترام المريض وخصوصيته مهمة",
        "المريض متعب جدا من الانتظار",
        "المريض حالته صعبة",
        "المريض المسن ما احد اهتم فيه",
        "المريض يحتاج رعاية",
        "مريض سكر ينتظر ساعتين",
    ],
)
def test_word_after_weak_title_is_not_a_name(masker: Masker, text: str) -> None:
    assert found(masker, text) == []


@pytest.mark.parametrize(
    "text, name",
    [
        ("المريضة نورة طاحت", "نورة"),
        ("شكرا للمريض خالد", "خالد"),
        ("المريض سعيد الغامدي طاح", "سعيد الغامدي"),
        ("المريض عبد الله تعب", "عبد الله"),
        ("المريض ابو فهد ينتظر", "ابو فهد"),
    ],
)
def test_common_names_after_weak_title(masker: Masker, text: str, name: str) -> None:
    assert found(masker, text) == [("PERSON", name)]


@pytest.mark.parametrize(
    "text",
    [
        "مافي احترام للمريض جوالي 0551234567",
        "ابني رقمه 0551234567",
        "الدكتور جواله 0551234567",
    ],
)
def test_contact_word_after_title_is_not_a_name(masker: Masker, text: str) -> None:
    assert found(masker, text) == [("PHONE", "0551234567")]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("الدكتور بدون ما يشوفني", []),
        ("زوجي وعياله تعبوا", []),
        ("الدكتور وليد ممتاز", [("PERSON", "وليد")]),
    ],
)
def test_function_words_and_conjunction_after_title(
    masker: Masker, text: str, expected: list[tuple[str, str]]
) -> None:
    assert found(masker, text) == expected


# --- names: "على" (on) folds like "علي" (Ali); "لطيفة" is "kind" and a name (0.1.4) -------


@pytest.mark.parametrize(
    "text, name",
    [
        ("الدكتور علي ممتاز", "علي"),
        ("اسم المريض محمد علي", "محمد علي"),
        ("المريض علي طاح", "علي"),
        ("شكرا للدكتور علي الحربي", "علي الحربي"),
        ("الدكتور محمد على طول ما يرد", "محمد"),
        ("اسمها لطيفة", "لطيفة"),
        ("اسم المريضة لطيفة", "لطيفة"),
        ("الممرضة نورة لطيفة ومتعاونة", "نورة"),
    ],
)
def test_names_spelled_like_stopwords(masker: Masker, text: str, name: str) -> None:
    assert found(masker, text) == [("PERSON", name)]


@pytest.mark.parametrize(
    "text",
    [
        "الدكتور على طول ما يرد",
        "المريض على السرير من الصبح",
        "اسم المريض على الملف غلط",
        "الممرضة لطيفة جدا",
        "الدكتور الي عالجني ممتاز",
        "الدكتور إلى الحين ما جا",
    ],
)
def test_stopwords_spelled_like_names(masker: Masker, text: str) -> None:
    assert found(masker, text) == []


# --- names: everyday English words after titles (0.1.5) ------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "the nurse didn't give me the medicine because she was busy",
        "the nurse doesn't care",
        "dr isn't here",
        "the nurse Im not sure",
        "doctor recommended surgery",
        "The doctor ever came? no",
        "the doctor showed me nothing",
        "nurse informed me late",
        "doctor behavior was bad",
        "the doctor because of him",
        "The Doctor Was Rude",
        "nurse The worst",
        "the doctor said wait",
    ],
)
def test_common_english_words_after_titles_are_not_names(masker: Masker, text: str) -> None:
    assert found(masker, text) == []


@pytest.mark.parametrize(
    "text, name",
    [
        ("Dr. Ahmed Was Rude And Late", "Ahmed"),
        ("Nurse Fatma Is Very Kind", "Fatma"),
        ("Dr. Said Al-Ghamdi explained everything", "Said Al-Ghamdi"),
        ("Dr. Will Smith", "Will Smith"),
        ("Dr. Abd Allah Saeed", "Abd Allah Saeed"),
        ("nurse joy was nice", "joy"),
    ],
)
def test_names_after_titles_stop_at_common_words(masker: Masker, text: str, name: str) -> None:
    assert found(masker, text) == [("PERSON", name)]


@pytest.mark.parametrize(
    "text", ["الدكتور خلوق جدا", "الدكتور ماشاءالله ممتاز", "الممرضة وايد زينة"]
)
def test_arabic_praise_after_title_is_not_a_name(masker: Masker, text: str) -> None:
    assert found(masker, text) == []


# --- phones written in groups or digit by digit (0.1.5) ------------------------------------


@pytest.mark.parametrize(
    "text, phone",
    [
        ("رقمي 0 5 5 1 2 3 4 5 6 7", "0 5 5 1 2 3 4 5 6 7"),
        ("call me 0 5 5 1 2 3 4 5 6 7 please", "0 5 5 1 2 3 4 5 6 7"),
        ("محمد 05512 34567", "05512 34567"),
        ("شكرا لكم 05512 34567", "05512 34567"),
        ("شكرا لكم ٠٥٥١٢ ٣٤٥٦٧", "٠٥٥١٢ ٣٤٥٦٧"),
        # 8-digit local numbers (Qatar, Kuwait, Bahrain, Oman) in phone-style groups
        ("محمد 5512 3456", "5512 3456"),
        ("شكرا لكم 5512 3456", "5512 3456"),
        ("شكرا لكم 5512-3456", "5512-3456"),
        ("thanks 55 12 34 56", "55 12 34 56"),
        ("محمد 5 5 1 2 3 4 5 6", "5 5 1 2 3 4 5 6"),
        # Saudi mobile written without its 0
        ("محمد 55 123 4567", "55 123 4567"),
        ("شكرا لكم 55123 4567", "55123 4567"),
    ],
)
def test_grouped_phone_numbers(masker: Masker, text: str, phone: str) -> None:
    assert found(masker, text) == [("PHONE", phone)]


@pytest.mark.parametrize("text", ["محمد 55123456", "شكرا لكم 55123456", "thanks 551234567"])
def test_bare_local_number_without_context_is_still_masked(masker: Masker, text: str) -> None:
    number = text.split()[-1]
    assert found(masker, text) == [("ID_NUMBER", number)]


@pytest.mark.parametrize(
    "text",
    [
        "الجرعة 1000.5 ملغ",
        "dose 2 x 500mg daily",
        "خذ 2 x 500mg بعد الأكل",
        "السعر 3000-5000 ريال",
        "rate 1 2 3 4 5 6 7 8 9 10",
        "الموعد 30 12 2025",
    ],
)
def test_doses_prices_lists_and_dates_are_not_phones(masker: Masker, text: str) -> None:
    assert found(masker, text) == []


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("the nurse missed my dose and the doctor came late", []),
        ("dr explained nothing, nurse forgot the medicine", []),
        ("thanks dr ahmed and nurse joy", ["ahmed", "joy"]),
        ("dr sultan very good", ["sultan"]),
        ("nurse grace helped", ["grace"]),
    ],
)
def test_lowercase_dictionary_words_after_titles_are_not_names(text: str, names: list[str]) -> None:
    rules = Masker(ner=False)
    assert [text[e.start : e.end] for e in rules.analyze(text) if e.type == "PERSON"] == names


@pytest.mark.parametrize(
    ("text", "names"),
    [
        # 0.1.7: words after Arabic titles that are not names (found on real comments)
        ("ورفضت الدكتورة البديلة بسبب عدم وجود أشعة", []),
        ("تم الحجز عند دكتورة رحاب وتم تغيير الدكتورة", ["رحاب"]),
        ("دكتورة اسنان ممتازة", []),
        ("الدكتور السوداني ما قصر", []),
        ("حولوني على دكتور اخر", []),
        ("الدكتورة رفضت تكشف علي", []),
        ("الطبيب يقول ان الحالة بسيطة", []),
        ("ممرضة التطعيم كانت لطيفة", []),
        ("دكتور التخدير شرح كل شي", []),
        ("الدكتور للكشف فقط", []),
        ("الدكتور الفاضل جزاه الله خير", []),
        ("الدكتورة سارة الجديدة ما فهمت علي", ["سارة"]),
        # names are still found
        ("شكرا للدكتور خالد الحربي", ["خالد الحربي"]),
        ("الدكتورة الجوهرة ممتازة", ["الجوهرة"]),
        ("الدكتور القحطاني ممتاز", ["القحطاني"]),
        ("الدكتور المناوب خالد ما رد", ["خالد"]),
    ],
)
def test_arabic_title_rule_on_real_comment_patterns(text: str, names: list[str]) -> None:
    rules = Masker(ner=False)
    found_names = [text[e.start : e.end] for e in rules.analyze(text) if e.type == "PERSON"]
    assert found_names == names
