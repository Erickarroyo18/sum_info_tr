import pandas as pd
import pytest

from prospect_cleaner.lead_selection import select_leads


def candidate(
    name,
    score=80,
    number="100123",
    validation="AVAILABLE",
    priority=3,
    title_status="QUALIFIED",
    contact_status="CANDIDATE",
):
    return {
        "contact_name": name,
        "contact_name_key": name.casefold(),
        "email_key": (
            name.lower().replace(" ", ".") + "@example.com"
            if priority in (1, 3)
            else ""
        ),
        "phone_key": (
            "5145550123" if priority in (2, 3) else ""
        ),
        "resolved_account_number": number,
        "job_title_score": score,
        "job_title_status": title_status,
        "contactability_priority": priority,
        "contact_status": contact_status,
        "lead_validation_status": validation,
    }


def run_selection(rows, accounts=None, maximum=3):

    if accounts is None:
        accounts = [("100123", "ELIGIBLE")]

    accounts = pd.DataFrame(
        accounts,
        columns=[
            "account_number_key",
            "processing_status",
        ],
    )

    contacts = pd.DataFrame(
        rows,
        columns=list(candidate("Example")),
    )

    return select_leads(
        accounts,
        contacts,
        max_contacts_per_account=maximum,
    )


def test_maximum_three_contacts():

    result = run_selection([
        candidate("Contact A", 100),
        candidate("Contact B", 90),
        candidate("Contact C", 80),
        candidate("Contact D", 70),
    ])

    assert len(result.selected) == 3
    assert len(result.alternatives) == 1


def test_prioritize_available_contacts():

    result = run_selection([
        candidate(
            "Contact A",
            100,
            validation="ACTIVE_LEAD",
        ),
        candidate("Contact B", 90),
        candidate("Contact C", 80),
        candidate("Contact D", 70),
    ])

    assert result.selected["contact_name"].tolist() == [
        "Contact B",
        "Contact C",
        "Contact D",
    ]

    assert result.review.empty


def test_insufficient_alternatives():

    result = run_selection([
        candidate("Contact A"),
        candidate(
            "Contact B",
            validation="ACTIVE_LEAD",
        ),
        candidate(
            "Contact C",
            validation="POSSIBLE_ACTIVE_LEAD",
        ),
    ])

    assert len(result.selected) == 1
    assert len(result.review) == 2


def test_only_existing_leads():

    result = run_selection([
        candidate(
            "Contact A",
            validation="ACTIVE_LEAD",
        ),
    ])

    assert result.selected.empty
    assert len(result.review) == 1

    assert result.accounts_summary.iloc[0][
        "account_selection_status"
    ] == "NEEDS_REVIEW"


def test_qualified_before_fallback():

    result = run_selection(
        [
            candidate("Contact A", 80),
            candidate(
                "Contact B",
                20,
                title_status="FALLBACK",
            ),
        ],
        maximum=1,
    )

    assert result.selected.iloc[0]["contact_name"] == (
        "Contact A"
    )


def test_contactability_priority():

    result = run_selection([
        candidate("Email Contact", priority=1),
        candidate("Phone Contact", priority=2),
        candidate("Both Contact", priority=3),
    ])

    assert result.selected["contact_name"].tolist() == [
        "Both Contact",
        "Phone Contact",
        "Email Contact",
    ]


def test_independent_accounts():

    result = run_selection(
        [
            candidate("Contact A", number="100123"),
            candidate("Contact B", number="100456"),
            candidate("Contact C", number="100456"),
        ],
        accounts=[
            ("100123", "ELIGIBLE"),
            ("100456", "ELIGIBLE"),
        ],
    )

    assert len(result.selected) == 3

    counts = result.selected.groupby(
        "resolved_account_number"
    ).size()

    assert counts["100123"] == 1
    assert counts["100456"] == 2


def test_account_without_contacts():

    result = run_selection(
        [candidate("Contact A")],
        accounts=[
            ("100123", "ELIGIBLE"),
            ("100456", "ELIGIBLE"),
        ],
    )

    assert len(result.accounts_without_contacts) == 1

    assert result.accounts_without_contacts.iloc[0][
        "account_number_key"
    ] == "100456"


def test_noneligible_account():

    with pytest.raises(ValueError):

        run_selection(
            [candidate("Contact A")],
            accounts=[("100123", "EXCLUDED")],
        )


def test_duplicate_candidates():

    with pytest.raises(ValueError, match="duplicados"):

        run_selection([
            candidate("Contact A"),
            candidate("Contact A"),
        ])


def test_invalid_maximum():

    with pytest.raises(ValueError):

        run_selection(
            [candidate("Contact A")],
            maximum=4,
        )


def test_deterministic_order():

    result = run_selection([
        candidate("Contact C"),
        candidate("Contact A"),
        candidate("Contact B"),
    ])

    assert result.selected["contact_name"].tolist() == [
        "Contact A",
        "Contact B",
        "Contact C",
    ]


def test_empty_contacts():

    result = run_selection([])

    assert result.selected.empty
    assert result.review.empty
    assert len(result.accounts_without_contacts) == 1


def test_custom_maximum():

    result = run_selection(
        [
            candidate("Contact A"),
            candidate("Contact B"),
        ],
        maximum=1,
    )

    assert len(result.selected) == 1
    assert len(result.alternatives) == 1


def test_not_evaluated_contact():

    result = run_selection([
        candidate(
            "Contact A",
            validation="NOT_EVALUATED",
            contact_status="DUPLICATE",
        ),
    ])

    assert result.selected.empty
    assert result.alternatives.empty
    assert len(result.accounts_requiring_enrichment) == 1