import pandas as pd
import pytest

from prospect_cleaner.schemas import LEADS_COLUMNS
from prospect_cleaner.lead_selection import select_leads

from prospect_cleaner.lead_generation import (
    LeadOutputConfig,
    generate_leads,
    format_lead_phone,
)


# Referencia geográfica ficticia para pruebas.

REGIONS = {
    ("Canada", "A1B 2C3"): "Province Test",
}


def account(number="100123"):
    return {
        "account_number_key": number,
        "account_name": "Company A",
        "postal_code": "A1B 2C3",
        "account_owner": "Sales Representative A",
        "processing_status": "ELIGIBLE",
    }


def contact(**overrides):

    data = {
        "resolved_account_number": "100123",
        "contact_name": "JOHN SMITH",
        "contact_name_key": "john smith",
        "email": "john@example.com",
        "email_key": "john@example.com",
        "phone": "5145550123",
        "phone_key": "5145550123",
        "country": "Canada",
        "city": "Original City",
        "postal_code": "A1B 2C3",
        "segment": "Corporate",
        "job_title": "IT Director",
        "job_title_score": 100,
        "job_title_status": "QUALIFIED",
        "contactability_priority": 3,
        "contact_status": "CANDIDATE",
        "lead_validation_status": "AVAILABLE",
    }

    data.update(overrides)

    return data


def make_selection(contacts=None, accounts=None):

    if contacts is None:
        contacts = [contact()]

    if accounts is None:
        accounts = [account()]

    account_frame = pd.DataFrame(
        accounts,
        columns=list(account()),
    )

    contact_frame = (
        pd.DataFrame(contacts)
        if contacts
        else pd.DataFrame(columns=list(contact()))
    )

    return select_leads(
        account_frame,
        contact_frame,
    )


def test_output_contract():

    result = generate_leads(
        make_selection(),
        postal_regions=REGIONS,
    )

    assert tuple(result.leads.columns) == LEADS_COLUMNS
    assert len(result.leads.columns) == 19

    assert result.leads.iloc[0]["Account number"] == "100123"

    assert result.leads.iloc[0]["Annual Revenue"] == ""
    assert result.leads.iloc[0]["Top Named Corporations"] == ""


@pytest.mark.parametrize("phone, expected", [
    ("5145550123", "(514) 555-0123"),
    ("+1 514 555 0123", "(514) 555-0123"),
    ("+442079460123", "+442079460123"),
    (None, ""),
])
def test_format_phone(phone, expected):
    assert format_lead_phone(phone) == expected


def test_name_title_case():

    result = generate_leads(
        make_selection(),
        postal_regions=REGIONS,
    )

    row = result.leads.iloc[0]

    assert row["FirstName"] == "John"
    assert row["LastName"] == "Smith"


def test_ambiguous_name():

    selection = make_selection([
        contact(contact_name="MARY ANN JONES"),
    ])

    result = generate_leads(
        selection,
        postal_regions=REGIONS,
    )

    assert result.leads.iloc[0]["FirstName"] == ""
    assert result.audit.iloc[0]["export_status"] == (
        "REVIEW_OUTPUT_DATA"
    )


def test_sales_representative():

    result = generate_leads(
        make_selection(),
        postal_regions=REGIONS,
    )

    row = result.leads.iloc[0]

    assert row["Lead source desc"] == (
        "Sales Representative A"
    )


def test_province_lookup():

    result = generate_leads(
        make_selection(),
        postal_regions=REGIONS,
    )

    assert result.leads.iloc[0]["City"] == "Province Test"


def test_missing_province():

    result = generate_leads(make_selection())

    assert result.leads.iloc[0]["City"] == ""

    assert "MISSING_PROVINCE" in (
        result.audit.iloc[0]["warnings"]
    )


def test_active_lead_review():

    selection = make_selection([
        contact(
            lead_validation_status="ACTIVE_LEAD",
        ),
    ])

    result = generate_leads(
        selection,
        postal_regions=REGIONS,
    )

    assert result.audit.iloc[0]["export_status"] == (
        "REVIEW_ACTIVE_LEAD"
    )

    assert result.ready.empty


def test_missing_accounts_at_end():

    selection = make_selection(
        accounts=[
            account("100123"),
            account("100456"),
        ]
    )

    result = generate_leads(
        selection,
        postal_regions=REGIONS,
    )

    assert len(result.leads) == 2

    assert result.leads.iloc[-1]["Account number"] == (
        "100456"
    )

    assert result.leads.iloc[-1]["FirstName"] == ""

    assert result.audit.iloc[-1]["export_status"] == (
        "NEEDS_ENRICHMENT"
    )


def test_configurable_fields():

    config = LeadOutputConfig(
        primary_campaign_source="Campaign A",
        currency_iso_code="CAD",
        owner="Assigned Owner",
        source="Campaign",
    )

    result = generate_leads(
        make_selection(),
        config,
        REGIONS,
    )

    row = result.leads.iloc[0]

    assert row["Primary Campaign Source"] == "Campaign A"
    assert row["CurrencyIsoCode"] == "CAD"
    assert row["Owner"] == "Assigned Owner"
    assert row["Source"] == "Campaign"


def test_email_only_contact():

    selection = make_selection([
        contact(
            phone=None,
            phone_key="",
            contactability_priority=1,
        ),
    ])

    result = generate_leads(
        selection,
        postal_regions=REGIONS,
    )

    assert len(result.ready) == 1
    assert result.leads.iloc[0]["Phone"] == ""


def test_international_phone():

    selection = make_selection([
        contact(phone="+442079460123"),
    ])

    result = generate_leads(
        selection,
        postal_regions=REGIONS,
    )

    assert result.leads.iloc[0]["Phone"] == (
        "+442079460123"
    )

    assert "NON_STANDARD_PHONE_FORMAT" in (
        result.audit.iloc[0]["warnings"]
    )


def test_empty_result():

    selection = make_selection(
        contacts=[],
        accounts=[],
    )

    result = generate_leads(selection)

    assert result.leads.empty
    assert result.audit.empty

    assert tuple(result.leads.columns) == LEADS_COLUMNS


def test_direct_province():

    selection = make_selection([
        contact(province="Province Test"),
    ])

    result = generate_leads(selection)

    assert result.leads.iloc[0]["City"] == (
        "Province Test"
    )