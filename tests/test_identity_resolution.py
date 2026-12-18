import pandas as pd

from prospect_cleaner.normalize import normalize_source

from prospect_cleaner.identity_resolution import (
    AccountIdentityIndex,
    resolve_account_references,
    resolve_contacts,
)


def make_index(rows):
    accounts = pd.DataFrame(
        rows,
        columns=["account_number", "account_name"],
    )

    return AccountIdentityIndex(
        normalize_source(accounts)
    )


def resolve(index, name):
    frame = normalize_source(
        pd.DataFrame({"account_name": [name]})
    )

    return resolve_account_references(
        frame,
        index,
    ).iloc[0]


def test_exact_name():
    index = make_index([
        ("100123", "ACME Inc."),
    ])

    row = resolve(index, " acme inc. ")

    assert row["identity_status"] == "MATCHED"
    assert row["resolved_account_number"] == "100123"


def test_repeated_account():
    index = make_index([
        ("100123", "ACME Inc."),
        ("100123", "ACME Inc."),
    ])

    row = resolve(index, "ACME Inc.")

    assert row["identity_status"] == "MATCHED"


def test_ambiguous_name():
    index = make_index([
        ("100123", "ACME Inc."),
        ("100456", "ACME Inc."),
    ])

    row = resolve(index, "ACME Inc.")

    assert row["identity_status"] == "AMBIGUOUS"
    assert row["resolved_account_number"] == ""
    assert row["candidate_account_numbers"] == (
        "100123", "100456"
    )


def test_legal_suffix_difference():
    index = make_index([
        ("100123", "ACME Inc."),
    ])

    row = resolve(index, "ACME LLC")

    assert row["identity_status"] == "MANUAL_REVIEW"
    assert row["resolved_account_number"] == ""


def test_fuzzy_name():
    index = make_index([
        ("100123", "International Technology Solutions"),
    ])

    row = resolve(
        index,
        "International Technolgy Solutions",
    )

    assert row["identity_status"] == "MANUAL_REVIEW"
    assert row["identity_method"] == "FUZZY_NAME"


def test_unmatched():
    index = make_index([
        ("100123", "ACME Inc."),
    ])

    row = resolve(index, "Completely Different")

    assert row["identity_status"] == "UNMATCHED"


def test_invalid_master_identifier():
    index = make_index([
        ("100123", "ACME Inc."),
        ("200456", "ACME Inc."),
    ])

    row = resolve(index, "ACME Inc.")

    assert row["identity_status"] == "MANUAL_REVIEW"


def test_conflicting_account_number():
    index = make_index([
        ("100123", "ACME Inc."),
        ("100123", "Different Company"),
    ])

    row = resolve(index, "ACME Inc.")

    assert row["identity_status"] == "AMBIGUOUS"


def test_invalid_reference_name():
    index = make_index([
        ("100123", "ACME Inc."),
    ])

    row = resolve(index, None)

    assert row["identity_status"] == "INVALID_NAME"


def test_conflicting_salesforce_account_id():
    index = make_index([
        ("100123", "Company A"),
        ("100456", "Company B"),
    ])

    contacts = normalize_source(
        pd.DataFrame({
            "account_name": [
                "Company A",
                "Company B",
            ],
            "account_id": [
                "001ABC123",
                "001ABC123",
            ],
        })
    )

    result = resolve_contacts(contacts, index)

    assert result["identity_status"].tolist() == [
        "AMBIGUOUS",
        "AMBIGUOUS",
    ]

    assert result["resolved_account_number"].tolist() == [
        "",
        "",
    ]


def test_empty_references():
    index = make_index([
        ("100123", "ACME Inc."),
    ])

    frame = normalize_source(
        pd.DataFrame(columns=["account_name"])
    )

    result = resolve_account_references(frame, index)

    assert result.empty
    assert "resolved_account_number" in result.columns
    assert "identity_status" in result.columns


def test_deterministic_candidates():
    rows = [
        ("100456", "ACME Inc."),
        ("100123", "ACME Inc."),
    ]

    first = resolve(make_index(rows), "ACME Inc.")

    second = resolve(
        make_index(list(reversed(rows))),
        "ACME Inc.",
    )

    assert (
        first["candidate_account_numbers"]
        == second["candidate_account_numbers"]
    )