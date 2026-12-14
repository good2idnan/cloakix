import pytest

from cloakix import Masker

from conftest import make_iban


@pytest.fixture(scope="module")
def pk():
    return Masker(languages=["ur", "en"], regions=["pk"], ner=False, catch_all_numbers=False)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("میرا نام علی خان ہے۔", "میرا نام <PERSON_1> ہے۔"),
        ("ڈاکٹر عائشہ صدیقی بہت اچھی ہیں۔", "ڈاکٹر <PERSON_1> بہت اچھی ہیں۔"),
        ("محترمہ زینب کے لیے", "محترمہ <PERSON_1> کے لیے"),
        ("مریض کا نام: عُمر ہے", "مریض کا نام: <PERSON_1> ہے"),
        ("جناب حمزہ صاحب", "جناب <PERSON_1> صاحب"),
        ("mera naam hina khan hai", "mera naam <PERSON_1> hai"),
        ("میرا فائل نمبر MX-34890 ہے", "میرا فائل نمبر <MRN_1> ہے"),
        ("بیمہ نمبر IN-49283", "بیمہ نمبر <INSURANCE_NUMBER_1>"),
        ("ڈاکٹر زین احمد sent info@example.org", "ڈاکٹر <PERSON_1> sent <EMAIL_1>"),
        ("کیا ڈاکٹر بہت اچھے ہیں؟", "کیا ڈاکٹر بہت اچھے ہیں؟"),
        ("قیمت ۵۰۰ روپے ہے۔", "قیمت ۵۰۰ روپے ہے۔"),
        ("مریض کو دوا دیں۔", "مریض کو دوا دیں۔"),
        ("نام بتائیں", "نام بتائیں"),
        ("بدنام شخص", "بدنام شخص"),
        ("Mujhe kal aana hai.", "Mujhe kal aana hai."),
    ],
)
def test_urdu(pk, text, expected):
    assert pk.mask(text).text == expected


def test_packs_are_independent():
    ur = Masker(languages=["ur"], regions=["gcc"], ner=True)
    assert not ur.ner_enabled
    assert ur.mask("میرا نام علی ہے۔ موبائل 0551234567").text == (
        "میرا نام <PERSON_1> ہے۔ موبائل <PHONE_1>"
    )
    assert not ur.analyze("کراچی")
    en = Masker(languages=["en"], regions=["pk"], ner=False)
    assert en.mask("Karachi 03001234567").text == "<LOCATION_1> <PHONE_1>"
    assert en.mask("میرا نام علی ہے").text == "میرا نام علی ہے"
    assert Masker(ner=False).mask("Karachi").text == "Karachi"
    assert not Masker(languages=["ur"], domains=[], ner=False).analyze("فائل نمبر 35211")


@pytest.mark.parametrize(
    "text,kind,value",
    [
        ("شناختی کارڈ نمبر ۳۵۲۰۲-۱۲۳۴۵۶۷-۱", "NATIONAL_ID", "۳۵۲۰۲-۱۲۳۴۵۶۷-۱"),
        ("NICOP: 4220112345671", "NATIONAL_ID", "4220112345671"),
        ("CNIC No. 4210112345672", "NATIONAL_ID", "4210112345672"),
        ("42101-1234567-2", "NATIONAL_ID", "42101-1234567-2"),
        ("NTN 4210112345672", "NATIONAL_ID", "4210112345672"),
        ("NTN: 7654321", "REFERENCE_NUMBER", "7654321"),
        ("پاسپورٹ AB1234567", "PASSPORT", "AB1234567"),
        ("Passport AB1234567", "PASSPORT", "AB1234567"),
        ("پوسٹل کوڈ ۵۴۰۰۰", "ADDRESS", "۵۴۰۰۰"),
        ("postal code 44000", "ADDRESS", "44000"),
        ("میں اسلام آباد میں ہوں", "LOCATION", "اسلام آباد"),
        ("Visit Lahore.", "LOCATION", "Lahore"),
    ],
)
def test_pk_formats(pk, text, kind, value):
    (entity,) = pk.analyze(text)
    assert (entity.type, text[entity.start : entity.end]) == (kind, value)


@pytest.mark.parametrize(
    "value",
    [
        "0300 1234567",
        "+92 321 1234567",
        "0092 310 1234567",
        "۰۳۶۱۱۲۳۴۵۶۷",
        "021 31234567",
        "+92 42 31234567",
    ],
)
def test_pk_phones(pk, value):
    (entity,) = pk.analyze(value)
    assert entity.recognizer == "phone_pk"
    assert value[entity.start : entity.end] == value


@pytest.mark.parametrize(
    "text",
    [
        "invoice 54",
        "4220112345671",
        "CNIC 42201-123456-1",
        "CNIC 12345678901234",
        "wrongCNIC 1234567890123",
        "CNIC pending. Total 4220112345671",
        "NTN 12345678",
        "7654321",
        "AB1234567",
        "passport AB123",
        "54000",
        "postal code 1234",
        "Karachites",
        "لاہوری",
        "03701234567",
        "0300123456",
    ],
)
def test_pk_ambiguous_and_malformed(pk, text):
    assert not pk.analyze(text)


def test_unrelated_order_is_not_a_cnic(pk):
    (entity,) = pk.analyze("CNIC pending. Order 4220112345671")
    assert entity.type == "REFERENCE_NUMBER"


def test_pk_iban(pk):
    iban = make_iban("PK", "TEST0000001123456702")
    assert pk.mask(iban).text == "<IBAN_1>"
    assert not any(e.type == "IBAN" for e in pk.analyze(iban[:-1] + "3"))
