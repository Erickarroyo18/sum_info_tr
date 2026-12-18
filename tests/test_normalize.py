import pandas as pd
import pytest

from prospect_cleaner.normalize import (
    normalize_account_number,
    normalize_account_id,
    normalize_account_name,
    normalize_email,
    normalize_source,
)


@pytest.mark.parametrize("value, expected", [
    ("100123", "100123"),
    (" 100123 ", "100123"),
    (100123, "100123"),
    (100123.0, "100123"),
    ("200123", ""),
    ("100ABC", ""),
    (100123.5, ""),
    (None, ""),
    (1001234567890123, ""),
    ("1001234567890123", "1001234567890123"),
])
def test_account_number(value, expected):
    assert normalize_account_number(value) == expected


@pytest.mark.parametrize("value, expected", [
    ("001ABC123", "001ABC123"),
    (" 001AbC123 ", "001AbC123"),
    ("100ABC123", ""),
    ("001ABC-123", ""),
    (None, ""),
])
def test_account_id(value, expected):
    assert normalize_account_id(value) == expected


@pytest.mark.parametrize("value, expected", [
    (" ACME   Inc. ", "acme inc."),
    ("ACME LLC", "acme llc"),
    ("Empresa ABC", "empresa abc"),
    (None, ""),
    ("---", ""),
])
def test_account_name(value, expected):
    assert normalize_account_name(value) == expected


@pytest.mark.parametrize("value, expected", [
    (" John@Example.com ", "john@example.com"),
    ("invalid-email", ""),
    ("john@example", ""),
    ("john @example.com", ""),
    (None, ""),
])
def test_email(value, expected):
    assert normalize_email(value) == expected


def test_preserve_original_values():
    original = pd.DataFrame({
        "account_number": [" 100123 "],
        "account_name": ["ACME Inc."],
        "email": ["John@Example.com"],
    })

    result = normalize_source(original)

    assert result.iloc[0]["account_number"] == " 100123 "
    assert result.iloc[0]["account_number_key"] == "100123"
    assert result.iloc[0]["email"] == "John@Example.com"
    assert result.iloc[0]["email_key"] == "john@example.com"


def test_normalization_status():
    data = pd.DataFrame({
        "account_number": ["100123", None, "200123"],
    })

    result = normalize_source(data)

    assert result["account_number_status"].tolist() == [
        "VALID",
        "MISSING",
        "INVALID",
    ]


def test_distinct_company_names():
    data = pd.DataFrame({
        "account_name": ["ACME Inc.", "ACME LLC"],
    })

    result = normalize_source(data)

    assert result["account_name_key"].nunique() == 2
    assert result["account_name_review_key"].nunique() == 1


def test_invalid_account_name():
    data = pd.DataFrame({
        "account_name": ["Unknown"],
    })

    result = normalize_source(data)

    assert result.iloc[0]["account_name_status"] == "INVALID"


def test_normalization_idempotence():
    data = pd.DataFrame({
        "account_number": [" 100123 "],
        "account_name": ["ACME Inc."],
    })

    first = normalize_source(data)
    second = normalize_source(first)

    pd.testing.assert_frame_equal(first, second)


def test_empty_dataframe():
    data = pd.DataFrame(columns=["account_number"])

    result = normalize_source(data)

    assert result.empty
    assert "account_number_key" in result.columns
    assert "account_number_status" in result.columns

from prospect_cleaner.normalize import normalize_phone


@pytest.mark.parametrize("value, expected", [
    ("(514) 555-0123", "5145550123"),
    ("+1 514 555 0123", "+15145550123"),
    (5145550123, "5145550123"),
    ("123", ""),
    ("abc1234", ""),
    (None, ""),
    ("5145550123 ext 5", ""),
])
def test_normalize_phone(value, expected):
    assert normalize_phone(value) == expected