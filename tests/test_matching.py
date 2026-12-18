import pandas as pd

from prospect_cleaner.normalize import normalize_source

from prospect_cleaner.identity_resolution import (
    AccountIdentityIndex,
    resolve_account_references,
)

from prospect_cleaner.matching import (
    exclude_resolved_open_accounts,
)


def run_matching(accounts, opportunities, all_are_open=True):

    accounts = normalize_source(
        pd.DataFrame(
            accounts,
            columns=["account_number", "account_name"],
        )
    )

    opportunities = normalize_source(
        pd.DataFrame(
            opportunities,
            columns=["account_name", "stage"],
        )
    )

    index = AccountIdentityIndex(accounts)

    resolved = resolve_account_references(
        opportunities,
        index,
    )

    return exclude_resolved_open_accounts(
        accounts,
        resolved,
        all_are_open=all_are_open,
    )


def test_exclude_confirmed_account():
    result = run_matching(
        [
            ("100123", "ACME Inc."),
            ("100456", "Different Company"),
        ],
        [("ACME Inc.", "Open")],
    )

    assert len(result.excluded) == 1
    assert len(result.eligible) == 1

    assert result.excluded.iloc[0]["account_number_key"] == (
        "100123"
    )


def test_open_only_ignores_stage():
    result = run_matching(
        [("100123", "ACME Inc.")],
        [("ACME Inc.", "Closed")],
        all_are_open=True,
    )

    assert len(result.excluded) == 1


def test_closed_opportunity():
    result = run_matching(
        [("100123", "ACME Inc.")],
        [("ACME Inc.", "Closed Won")],
        all_are_open=False,
    )

    assert len(result.eligible) == 1
    assert result.excluded.empty


def test_ambiguous_opportunity():
    result = run_matching(
        [
            ("100123", "ACME Inc."),
            ("100456", "ACME Inc."),
        ],
        [("ACME Inc.", "Open")],
    )

    assert result.excluded.empty
    assert len(result.review) == 2


def test_possible_opportunity():
    result = run_matching(
        [("100123", "ACME Inc.")],
        [("ACME LLC", "Open")],
    )

    assert result.excluded.empty
    assert len(result.review) == 1


def test_unknown_stage():
    result = run_matching(
        [("100123", "ACME Inc.")],
        [("ACME Inc.", "Unknown Stage")],
        all_are_open=False,
    )

    assert len(result.review) == 1
    assert result.excluded.empty
    assert not result.comparison_complete


def test_unmatched_opportunity():
    result = run_matching(
        [("100123", "ACME Inc.")],
        [("Different Company", "Open")],
    )

    assert len(result.eligible) == 1
    assert len(result.unresolved_opportunities) == 1
    assert not result.comparison_complete


def test_invalid_account():
    result = run_matching(
        [("200123", "ACME Inc.")],
        [],
    )

    assert len(result.invalid) == 1
    assert result.eligible.empty


def test_duplicate_account():
    result = run_matching(
        [
            ("100123", "ACME Inc."),
            ("100123", "ACME Inc."),
        ],
        [],
    )

    assert len(result.review) == 2
    assert result.eligible.empty


def test_multiple_opportunities():
    result = run_matching(
        [("100123", "ACME Inc.")],
        [
            ("ACME Inc.", "Open"),
            ("ACME Inc.", "Open"),
        ],
    )

    assert len(result.excluded) == 1
    assert len(result.evidence) == 2


def test_empty_opportunities():
    result = run_matching(
        [("100123", "ACME Inc.")],
        [],
    )

    assert len(result.eligible) == 1
    assert result.evidence.empty
    assert result.comparison_complete


def test_confirmed_match_has_priority():
    result = run_matching(
        [("100123", "ACME Inc.")],
        [
            ("ACME Inc.", "Open"),
            ("ACME LLC", "Open"),
        ],
    )

    assert len(result.excluded) == 1
    assert result.review.empty
    assert len(result.evidence) == 2