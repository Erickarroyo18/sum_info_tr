import pandas as pd
import pytest

from prospect_cleaner.detection import canonicalize_source


def test_accounts_schema():
    raw = pd.DataFrame({
        "SP Costumen#": ["100123"],
        "SP Costumer Name": ["Company A"],
        "Código postal": ["A1B2C3"],
    })

    result, mapping = canonicalize_source(raw, "accounts")

    assert result.iloc[0]["account_number"] == "100123"
    assert result.iloc[0]["account_name"] == "Company A"
    assert mapping["account_number"] == "SP Costumen#"


def test_contacts_schema():
    raw = pd.DataFrame({
        "Primary Contact": ["John Smith"],
        "Account ID": ["001ABC123"],
        "Account Name": ["Company A"],
        "Contact: Email": ["john@example.com"],
    })

    result, _ = canonicalize_source(raw, "contacts")

    assert result.iloc[0]["account_id"] == "001ABC123"
    assert pd.isna(result.iloc[0]["account_number"])


def test_missing_required_column():
    raw = pd.DataFrame({
        "Account Name": ["Company A"],
    })

    with pytest.raises(ValueError, match="obligatorio"):
        canonicalize_source(raw, "accounts")


def test_ambiguous_column():
    raw = pd.DataFrame({
        "Account Number": ["100123"],
        "Account Name": ["Company A"],
        "SP Customer Name": ["Company B"],
    })

    with pytest.raises(ValueError, match="ambiguo"):
        canonicalize_source(raw, "accounts")


def test_explicit_override():
    raw = pd.DataFrame({
        "Account Number": ["100123"],
        "Account Name": ["Company A"],
        "SP Customer Name": ["Company B"],
    })

    result, _ = canonicalize_source(
        raw,
        "accounts",
        {"account_name": "SP Customer Name"},
    )

    assert result.iloc[0]["account_name"] == "Company B"


def test_optional_columns():
    raw = pd.DataFrame({
        "Account Number": ["100123"],
        "Account Name": ["Company A"],
    })

    result, _ = canonicalize_source(raw, "accounts")

    assert pd.isna(result.iloc[0]["postal_code"])