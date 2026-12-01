from src.ingestion.text_cleaner import fix_arabic_digit_runs, is_rtl, normalize_text


def test_normalize_strips_invisibles_and_nfkc():
    assert normalize_text("a​b﻿ c  ") == "ab c"
    assert normalize_text("ﬁle") == "file"
    assert normalize_text("") == ""
    assert normalize_text("   ") == ""


def test_rtl_detection():
    assert is_rtl("هذا نص عربي طويل بما فيه الكفاية") is True
    assert is_rtl("This is plain English text") is False
    assert is_rtl("") is False
    assert is_rtl("123 456") is False


def test_rtl_threshold_is_proportional():
    assert is_rtl("عربي english", threshold=0.3) is True
    assert is_rtl("عربي english text here more words", threshold=0.9) is False


def test_digit_runs_are_reversed():
    assert fix_arabic_digit_runs("في ٨٢ أكتوبر سنة ٣٨٨١") == "في ٢٨ أكتوبر سنة ١٨٨٣"


def test_single_digits_are_left_alone():
    assert fix_arabic_digit_runs("مادة ٩ من القانون") == "مادة ٩ من القانون"


def test_latin_digits_are_untouched():
    assert fix_arabic_digit_runs("issued in 1883 and 28 October") == (
        "issued in 1883 and 28 October"
    )


def test_reversal_is_an_involution():
    original = "مادة ٣٠ سنة ٩٤٩١"
    assert fix_arabic_digit_runs(fix_arabic_digit_runs(original)) == original
