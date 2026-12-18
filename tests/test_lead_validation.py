import pandas as pd

from prospect_cleaner.normalize import (
    normalize_source,
    normalize_email,
)

from prospect_cleaner.lead_validation import (
    validate_against_active_leads,
)


def candidate(
    name="John Smith",
    email="john@example.com",
    number="100123",
    company="Company A",
    title_status="QUALIFIED",
    contact_status="CANDIDATE",
):
    return {
        "contact_name": name,
        "contact_name_key": name.casefold(),
        "email": email,
        "email_key": normalize_email(email),
        "resolved_account_number": number,
        "target_account_name": company,
        "job_title_status": title_status,
        "contact_status": contact_status,
    }


def active_lead(
    first="John",
    last="Smith",
    email="john@example.com",
    number="100123",
    company="Company A",
):
    return {
        "first_name": first,
        "last_name": last,
        "email": email,
        "account_number": number,
        "account_name": company,
    }


def run_validation(leads, contacts=None):

    if contacts is None:
        contacts = [candidate()]

    active = normalize_source(
        pd.DataFrame(
            leads,
            columns=[
                "first_name",
                "last_name",
                "email",
                "account_number",
                "account_name",
            ],
        )
    )

    return validate_against_active_leads(
        pd.DataFrame(contacts),
        active,
    )


def test_available_contact():
    result = run_validation([
        active_lead(
            first="Mary",
            last="Jones",
            email="mary@example.com",
        ),
    ])

    assert len(result.available) == 1


def test_existing_email():
    result = run_validation([active_lead()])

    assert len(result.existing) == 1
    assert result.available.empty


def test_existing_email_different_account():
    result = run_validation([
        active_lead(
            number="100456",
            company="Company B",
        ),
    ])

    assert len(result.existing) == 1


def test_same_person_different_email():
    result = run_validation([
        active_lead(email="john.old@example.com"),
    ])

    assert len(result.review) == 1
    assert result.available.empty


def test_phone_only_contact():
    result = run_validation(
        [active_lead()],
        [candidate(email=None)],
    )

    assert len(result.review) == 1


def test_same_name_different_account():
    result = run_validation([
        active_lead(
            email="another@example.com",
            number="100456",
            company="Company B",
        ),
    ])

    assert len(result.available) == 1


def test_missing_sap_same_company():
    result = run_validation([
        active_lead(
            number=None,
            email="another@example.com",
        ),
    ])

    assert len(result.review) == 1


def test_missing_account_reference():
    result = run_validation([
        active_lead(
            number=None,
            company=None,
            email=None,
        ),
    ])

    assert len(result.review) == 1


def test_incomplete_active_lead():
    result = run_validation([
        active_lead(
            first=None,
            last=None,
            email=None,
        ),
    ])

    assert len(result.incomplete_active_leads) == 1

    assert (
        result.incomplete_active_leads.iloc[0][
            "reference_status"
        ] == "UNVERIFIABLE"
    )


def test_fallback_contact():
    result = run_validation(
        [],
        [candidate(title_status="FALLBACK")],
    )

    assert len(result.available) == 1


def test_contact_not_candidate():
    result = run_validation(
        [],
        [candidate(contact_status="DUPLICATE")],
    )

    assert result.available.empty

    assert result.contacts.iloc[0][
        "lead_validation_status"
    ] == "NOT_EVALUATED"


def test_empty_active_leads():
    result = run_validation([])

    assert len(result.available) == 1
    assert result.evidence.empty

    assert "match_reason" in result.evidence.columns


def test_multiple_matching_active_leads():
    result = run_validation([
        active_lead(),
        active_lead(),
    ])

    assert len(result.existing) == 1
    assert len(result.evidence) == 2


def test_active_lead_without_name():
    result = run_validation([
        active_lead(
            first=None,
            last=None,
        ),
    ])

    assert len(result.existing) == 1


def test_empty_contacts():

    contacts = pd.DataFrame(
        columns=list(candidate())
    )

    active = normalize_source(
        pd.DataFrame([active_lead()])
    )

    result = validate_against_active_leads(
        contacts,
        active,
    )

    assert result.contacts.empty

    assert "lead_validation_status" in (
        result.contacts.columns
    )