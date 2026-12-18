import pandas as pd

from prospect_cleaner.normalize import normalize_source

from prospect_cleaner.identity_resolution import (
    AccountIdentityIndex,
    resolve_account_references,
)

from prospect_cleaner.contact_processing import process_contacts


def contact(
    name="John Smith",
    email="john@example.com",
    company="Company A",
    **kwargs,
):
    return {
        "contact_name": name,
        "email": email,
        "account_name": company,
        **kwargs,
    }


def run_contacts(rows, accounts=None):

    if accounts is None:
        accounts = [
            ("100123", "Company A", "ELIGIBLE"),
        ]

    master = normalize_source(
        pd.DataFrame(
            accounts,
            columns=[
                "account_number",
                "account_name",
                "processing_status",
            ],
        )
    )

    frame = (
        pd.DataFrame(rows)
        if rows
        else pd.DataFrame(
            columns=["contact_name", "email", "account_name"]
        )
    )

    frame = normalize_source(frame)

    index = AccountIdentityIndex(master)

    resolved = resolve_account_references(
        frame,
        index,
    )

    return process_contacts(master, resolved)


def test_valid_contact():
    result = run_contacts([contact()])

    assert len(result.candidates) == 1

    assert result.candidates.iloc[0][
        "resolved_account_number"
    ] == "100123"


def test_excluded_account():
    result = run_contacts(
        [contact()],
        [("100123", "Company A", "EXCLUDED")],
    )

    assert len(result.account_not_eligible) == 1
    assert result.candidates.empty


def test_orphan_contact():
    result = run_contacts([
        contact(company="Unknown Company"),
    ])

    assert len(result.orphans) == 1


def test_ambiguous_account():
    result = run_contacts(
        [contact()],
        [
            ("100123", "Company A", "ELIGIBLE"),
            ("100456", "Company A", "ELIGIBLE"),
        ],
    )

    assert len(result.review) == 1


def test_missing_email():
    result = run_contacts([
        contact(email=None),
    ])

    assert len(result.needs_enrichment) == 1
    assert result.candidates.empty


def test_missing_contact_name():
    result = run_contacts([
        contact(name=None),
    ])

    assert len(result.needs_enrichment) == 1


def test_repeated_contact():
    result = run_contacts([
        contact(opportunity_name="Opportunity 1"),
        contact(opportunity_name="Opportunity 2"),
    ])

    assert len(result.candidates) == 1
    assert len(result.duplicates) == 1


def test_most_complete_contact():
    result = run_contacts([
        contact(),
        contact(job_title="IT Director", phone="1234567890"),
    ])

    assert len(result.candidates) == 1
    assert len(result.duplicates) == 1

    assert result.candidates.iloc[0]["job_title"] == (
        "IT Director"
    )


def test_conflicting_job_titles():
    result = run_contacts([
        contact(job_title="IT Director"),
        contact(job_title="Sales Manager"),
    ])

    assert len(result.review) == 2
    assert result.candidates.empty


def test_email_shared_across_accounts():
    result = run_contacts(
        [
            contact(company="Company A"),
            contact(company="Company B"),
        ],
        [
            ("100123", "Company A", "ELIGIBLE"),
            ("100456", "Company B", "ELIGIBLE"),
        ],
    )

    assert len(result.review) == 2
    assert result.candidates.empty


def test_same_name_different_emails():
    result = run_contacts([
        contact(email="john@example.com"),
        contact(email="john.smith@example.com"),
    ])

    assert len(result.review) == 2


def test_distinct_contacts_same_account():
    result = run_contacts([
        contact(),
        contact(
            name="Mary Jones",
            email="mary@example.com",
        ),
    ])

    assert len(result.candidates) == 2
    assert result.duplicates.empty


def test_account_without_candidates():
    result = run_contacts(
        [contact()],
        [
            ("100123", "Company A", "ELIGIBLE"),
            ("100456", "Company B", "ELIGIBLE"),
        ],
    )

    assert len(result.accounts_without_candidates) == 1

    assert result.accounts_without_candidates.iloc[0][
        "account_number_key"
    ] == "100456"


def test_empty_contacts():
    result = run_contacts([])

    assert result.candidates.empty
    assert len(result.accounts_without_candidates) == 1

def test_phone_only_contact():
    result = run_contacts([
        contact(email=None, phone="5145550123"),
    ])

    assert len(result.candidates) == 1
    assert result.candidates.iloc[0]["contactability"] == (
        "PHONE_ONLY"
    )


def test_email_only_contact():
    result = run_contacts([
        contact(),
    ])

    assert len(result.candidates) == 1
    assert result.candidates.iloc[0]["contactability"] == (
        "EMAIL_ONLY"
    )


def test_both_contact_channels():
    result = run_contacts([
        contact(phone="5145550123"),
    ])

    assert len(result.candidates) == 1
    assert result.candidates.iloc[0]["contactability"] == "BOTH"


def test_no_valid_contact_channels():
    result = run_contacts([
        contact(
            email="invalid-email",
            phone="123",
        ),
    ])

    assert len(result.needs_enrichment) == 1
    assert result.candidates.empty


def test_repeated_phone_only_contact():
    result = run_contacts([
        contact(email=None, phone="5145550123"),
        contact(email=None, phone="(514) 555-0123"),
    ])

    assert len(result.candidates) == 1
    assert len(result.duplicates) == 1


def test_prefer_both_channels():
    result = run_contacts([
        contact(email=None, phone="5145550123"),
        contact(phone="5145550123"),
    ])

    assert len(result.candidates) == 1
    assert len(result.duplicates) == 1

    assert result.candidates.iloc[0]["contactability"] == "BOTH"


def test_shared_phone_different_people():
    result = run_contacts([
        contact(
            email=None,
            phone="5145550123",
        ),
        contact(
            name="Mary Jones",
            email=None,
            phone="5145550123",
        ),
    ])

    assert len(result.candidates) == 2


def test_same_name_disjoint_channels():
    result = run_contacts([
        contact(),
        contact(
            email=None,
            phone="5145550123",
        ),
    ])

    assert len(result.review) == 2
    assert result.candidates.empty

def test_exclude_internal_contact():

    result = run_contacts([
        contact(email="john@thomsonreuters.com"),
    ])

    assert len(result.excluded) == 1
    assert result.candidates.empty


def test_exclude_internal_contact_with_phone():

    result = run_contacts([
        contact(
            email="John@THOMSONREUTERS.COM",
            phone="5145550123",
        ),
    ])

    assert len(result.excluded) == 1
    assert result.candidates.empty


def test_similar_external_domain():

    result = run_contacts([
        contact(email="john@notthomsonreuters.com"),
    ])

    assert len(result.candidates) == 1