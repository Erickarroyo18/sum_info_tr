
"""
Contratos de datos del sistema Prospect Cleaner.

Define los campos internos de las fuentes y la estructura
obligatoria del archivo final de Leads.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TableSchema:
    """Describe la estructura interna de una fuente de datos."""

    name: str
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()

    @property
    def columns(self) -> tuple[str, ...]:
        return self.required + self.optional


ACCOUNTS_SCHEMA = TableSchema(
    name="accounts",
    required=(
        "account_number",
        "account_name",
    ),
    optional=(
        "account_owner",
        "postal_code",
        "account_id",
    ),
)


OPPORTUNITIES_SCHEMA = TableSchema(
    name="opportunities",
    required=(
        "account_name",
        "opportunity_name",
    ),
    optional=(
        "account_number",
        "account_id",
        "owner_role",
        "opportunity_owner",
        "stage",
        "fiscal_period",
        "amount",
        "expected_revenue",
        "probability",
        "age",
        "close_date",
        "created_date",
        "next_step",
        "source",
        "opportunity_type",
        "contact_email",
    ),
)


CONTACTS_SCHEMA = TableSchema(
    name="contacts",
    required=(
        "contact_name",
        "account_name",
        "account_id",
    ),
    optional=(
        "account_number",
        "email",
        "opportunity_name",
        "amount",
        "phone",
        "job_title",
        "country",
        "city",
        "postal_code",
        "segment",
        "opportunity_owner",
        "close_date",
        "created_date",
        "source",
        "created_by",
        "stage",
    ),
)


ACTIVE_LEADS_SCHEMA = TableSchema(
    name="active_leads",
    required=(
        "account_number",
        "first_name",
        "last_name",
        "email",
    ),
    optional=(
        "created_date",
        "owner",
        "job_title",
        "account_name",
        "source",
        "street",
        "rating",
    ),
)


LEADS_COLUMNS = (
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


SOURCE_SCHEMAS = {
    "accounts": ACCOUNTS_SCHEMA,
    "opportunities": OPPORTUNITIES_SCHEMA,
    "contacts": CONTACTS_SCHEMA,
    "active_leads": ACTIVE_LEADS_SCHEMA,
}
