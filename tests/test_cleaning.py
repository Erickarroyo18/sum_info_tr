import pandas as pd

from prospect_cleaner.cleaning import clean_normalized_accounts
from prospect_cleaner.normalize import normalize_source

from prospect_cleaner.identity_resolution import (
    AccountIdentityIndex,
    resolve_account_references,
)

from prospect_cleaner.matching import (
    exclude_resolved_open_accounts,
)


def prepare(rows):
    data = pd.DataFrame(
        rows,
        columns=[
            "account_number",
            "account_name",
            "postal_code",
        ],
    )

    return normalize_source(data)


def test_exact_duplicate():
    accounts = prepare([
        ("100123", "ACME Inc.", "A1B2C3"),
        ("100123", "ACME Inc.", "A1B2C3"),
    ])

    result = clean_normalized_accounts(accounts)

    assert result["cleaning_status"].tolist() == [
        "READY",
        "DUPLICATE",
    ]

    assert len(result) == 2


def test_complementary_data():
    accounts = prepare([
        ("100123", "ACME Inc.", None),
        ("100123", "ACME Inc.", "A1B2C3"),
    ])

    result = clean_normalized_accounts(accounts)

    assert result["cleaning_reason"].tolist() == [
        "COMPLEMENTARY_ACCOUNT_DATA",
        "COMPLEMENTARY_ACCOUNT_DATA",
    ]


def test_conflicting_data():
    accounts = prepare([
        ("100123", "ACME Inc.", "A1B2C3"),
        ("100123", "ACME Inc.", "D4E5F6"),
    ])

    result = clean_normalized_accounts(accounts)

    assert result["cleaning_reason"].tolist() == [
        "CONFLICTING_ACCOUNT_DATA",
        "CONFLICTING_ACCOUNT_DATA",
    ]


def test_same_name_different_numbers():
    accounts = prepare([
        ("100123", "ACME Inc.", "A1B2C3"),
        ("100456", "ACME Inc.", "A1B2C3"),
    ])

    result = clean_normalized_accounts(accounts)

    assert result["cleaning_status"].tolist() == [
        "READY",
        "READY",
    ]


def test_invalid_account():
    accounts = prepare([
        ("200123", "ACME Inc.", "A1B2C3"),
    ])

    result = clean_normalized_accounts(accounts)

    assert result.iloc[0]["cleaning_status"] == "INVALID"


def test_compare_original_columns():
    accounts = prepare([
        ("100123", "ACME Inc.", "A1B2C3"),
        ("100123", "ACME Inc.", "A1B2C3"),
    ])

    raw = pd.DataFrame({
        "SP Costumen#": ["100123", "100123"],
        "SP Costumer Name": ["ACME Inc.", "ACME Inc."],
        "AE#1": ["Owner A", "Owner B"],
    })

    result = clean_normalized_accounts(accounts, raw)

    assert result["cleaning_status"].tolist() == [
        "MANUAL_REVIEW",
        "MANUAL_REVIEW",
    ]


def test_deterministic_representative():
    accounts = prepare([
        ("100123", "ACME Inc.", "A1B2C3"),
        ("100123", "ACME Inc.", "A1B2C3"),
    ])

    accounts["_source_row"] = [3, 2]

    result = clean_normalized_accounts(accounts)

    assert result["cleaning_status"].tolist() == [
        "DUPLICATE",
        "READY",
    ]

    assert result.iloc[0]["duplicate_of_source_row"] == 2


def run_exclusion(accounts):
    accounts = clean_normalized_accounts(accounts)

    index = AccountIdentityIndex(accounts)

    opportunities = normalize_source(
        pd.DataFrame(columns=["account_name"])
    )

    opportunities = resolve_account_references(
        opportunities,
        index,
    )

    return exclude_resolved_open_accounts(
        accounts,
        opportunities,
    )


def test_duplicate_matching_integration():
    accounts = prepare([
        ("100123", "ACME Inc.", "A1B2C3"),
        ("100123", "ACME Inc.", "A1B2C3"),
    ])

    result = run_exclusion(accounts)

    assert len(result.eligible) == 1
    assert len(result.duplicates) == 1
    assert result.review.empty


def test_conflicting_matching_integration():
    accounts = prepare([
        ("100123", "ACME Inc.", "A1B2C3"),
        ("100123", "ACME Inc.", "D4E5F6"),
    ])

    result = run_exclusion(accounts)

    assert len(result.review) == 2
    assert result.eligible.empty


def test_empty_accounts():
    accounts = prepare([])

    result = clean_normalized_accounts(accounts)

    assert result.empty
    assert "cleaning_status" in result.columns
    assert "cleaning_reason" in result.columns