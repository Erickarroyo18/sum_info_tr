
import pytest

from prospect_cleaner.schemas import (
    SOURCE_SCHEMAS,
    LEADS_COLUMNS,
    ACCOUNTS_SCHEMA,
)


@pytest.mark.parametrize(
    "schema",
    SOURCE_SCHEMAS.values(),
)
def test_schema_has_unique_columns(schema):
    assert len(schema.columns) == len(set(schema.columns))


@pytest.mark.parametrize(
    "schema",
    SOURCE_SCHEMAS.values(),
)
def test_required_and_optional_are_disjoint(schema):
    required = set(schema.required)
    optional = set(schema.optional)

    assert required.isdisjoint(optional)


def test_accounts_requires_account_number():
    assert "account_number" in ACCOUNTS_SCHEMA.required


def test_leads_has_19_columns():
    assert len(LEADS_COLUMNS) == 19


def test_leads_columns_are_unique():
    assert len(LEADS_COLUMNS) == len(set(LEADS_COLUMNS))


def test_leads_column_order():
    assert LEADS_COLUMNS == (
        "FirstName",
        "LastName",
        "Email",
        "Account number",
        "Account Name",
        "Title",
        "Phone",
        "Country",
        "City",
        "Zip/Postal Code",
        "Lead source desc",
        "Frozen Market Current Year Segment L1",
        "Top Named Corporations",
        "Annual Revenue",
        "Description",
        "Primary Campaign Source",
        "Owner",
        "CurrencyIsoCode",
        "Source",
    )


def test_available_sources():
    assert set(SOURCE_SCHEMAS) == {
        "accounts",
        "opportunities",
        "contacts",
        "active_leads",
    }
