import pandas as pd

from prospect_cleaner.matching import (
    AccountExclusionResult,
)

from prospect_cleaner.pipeline import (
    _comparison_complete_for_eligible,
)


def make_exclusion(unresolved):

    accounts = pd.DataFrame([
        {
            "account_number_key": "100123",
            "processing_status": "ELIGIBLE",
        },
        {
            "account_number_key": "100456",
            "processing_status": "MANUAL_REVIEW",
        },
    ])

    opportunities = pd.DataFrame(
        unresolved
    )

    return AccountExclusionResult(
        accounts=accounts,
        opportunities=opportunities,
        evidence=pd.DataFrame(),
        unresolved_opportunities=opportunities,
    )


def test_complete_comparison():

    exclusion = make_exclusion([])

    assert _comparison_complete_for_eligible(
        exclusion
    ) is True


def test_unmatched_blocks_by_default():

    exclusion = make_exclusion([
        {
            "identity_status": "UNMATCHED",
            "account_name_status": "VALID",
            "candidate_account_numbers": (),
        }
    ])

    assert _comparison_complete_for_eligible(
        exclusion
    ) is False


def test_authorized_unmatched():

    exclusion = make_exclusion([
        {
            "identity_status": "UNMATCHED",
            "account_name_status": "VALID",
            "candidate_account_numbers": (),
        }
    ])

    assert _comparison_complete_for_eligible(
        exclusion,
        allow_unmatched=True,
    ) is True

    assert exclusion.comparison_complete is False


def test_local_review_does_not_block_others():

    exclusion = make_exclusion([
        {
            "identity_status": "MANUAL_REVIEW",
            "account_name_status": "VALID",
            "candidate_account_numbers": (
                "100456",
            ),
        }
    ])

    assert _comparison_complete_for_eligible(
        exclusion
    ) is True


def test_ambiguous_eligible_account_blocks():

    exclusion = make_exclusion([
        {
            "identity_status": "MANUAL_REVIEW",
            "account_name_status": "VALID",
            "candidate_account_numbers": (
                "100123",
            ),
        }
    ])

    assert _comparison_complete_for_eligible(
        exclusion,
        allow_unmatched=True,
    ) is False


def test_invalid_identity_blocks():

    exclusion = make_exclusion([
        {
            "identity_status": "INVALID_NAME",
            "account_name_status": "INVALID",
            "candidate_account_numbers": (),
        }
    ])

    assert _comparison_complete_for_eligible(
        exclusion,
        allow_unmatched=True,
    ) is False


def test_unknown_stage_in_review():

    exclusion = make_exclusion([
        {
            "identity_status": "MATCHED",
            "account_name_status": "VALID",
            "resolved_account_number": "100456",
            "opportunity_status": "UNKNOWN",
        }
    ])

    assert _comparison_complete_for_eligible(
        exclusion
    ) is True