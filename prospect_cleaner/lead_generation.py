from dataclasses import dataclass

import pandas as pd

from .schemas import LEADS_COLUMNS
from .normalize import (
    clean_display_name,
    normalize_email,
    normalize_phone,
)
from .lead_selection import LeadSelectionResult


@dataclass(frozen=True)
class LeadOutputConfig:
    segment: str = ""
    primary_campaign_source: str = ""
    owner: str = ""
    currency_iso_code: str = ""
    source: str = ""
    description: str = ""


@dataclass
class LeadGenerationResult:
    leads: pd.DataFrame
    audit: pd.DataFrame

    @property
    def ready(self):
        return self.leads[
            self.audit["export_status"] == "READY"
        ].copy()


def split_contact_name(value):

    name = clean_display_name(value)

    parts = name.split()

    if len(parts) != 2:
        return "", ""

    return parts[0].title(), parts[1].title()


def format_lead_phone(value):

    phone = normalize_phone(value)

    if phone.startswith("+1") and len(phone) == 12:
        phone = phone[2:]

    if len(phone) == 10 and phone.isdigit():

        return (
            f"({phone[:3]}) "
            f"{phone[3:6]}-{phone[6:]}"
        )

    return phone


def postal_region_key(country, postal_code):

    country = clean_display_name(country).casefold()

    postal_code = "".join(
        clean_display_name(postal_code).upper().split()
    )

    return country, postal_code


def resolve_province(contact, postal_code, postal_regions):

    province = clean_display_name(
        contact.get("province")
    )

    if province:
        return province

    key = postal_region_key(
        contact.get("country"),
        postal_code,
    )

    if not all(key):
        return ""

    return clean_display_name(
        postal_regions.get(key)
    )


def _base_lead(account, config):

    record = {
        column: ""
        for column in LEADS_COLUMNS
    }

    record.update({
        "Account number": account["account_number_key"],
        "Account Name": clean_display_name(
            account.get("account_name")
        ),
        "Zip/Postal Code": clean_display_name(
            account.get("postal_code")
        ),
        "Lead source desc": clean_display_name(
            account.get("account_owner")
        ),
        "Frozen Market Current Year Segment L1": (
            config.segment
        ),
        "Description": config.description,
        "Primary Campaign Source": (
            config.primary_campaign_source
        ),
        "Owner": config.owner,
        "CurrencyIsoCode": config.currency_iso_code,
        "Source": config.source,
    })

    return record


def generate_leads(
    selection: LeadSelectionResult,
    config=None,
    postal_regions=None,
) -> LeadGenerationResult:

    config = config or LeadOutputConfig()

    regions = {}

    for key, value in (postal_regions or {}).items():

        country, postal_code = key

        normalized_key = postal_region_key(
            country,
            postal_code,
        )

        if not all(normalized_key):
            raise ValueError(
                "Referencia geográfica incompleta"
            )

        province = clean_display_name(value)

        if (
            normalized_key in regions
            and regions[normalized_key] != province
        ):
            raise ValueError(
                "Referencias geográficas contradictorias"
            )

        regions[normalized_key] = province

    accounts = {
        row["account_number_key"]: row
        for row in selection.accounts_summary.to_dict(
            "records"
        )
    }

    records = []
    audit = []

    contacts = pd.concat(
        [
            selection.selected,
            selection.review,
        ],
        ignore_index=True,
    ).sort_values(
        ["resolved_account_number", "selection_rank"]
    )

    for contact in contacts.to_dict("records"):

        number = contact["resolved_account_number"]

        account = accounts[number]

        record = _base_lead(account, config)

        warnings = []

        first, last = split_contact_name(
            contact.get("contact_name")
        )

        if not first or not last:
            warnings.append("NAME_SPLIT_REVIEW")

        phone = format_lead_phone(
            contact.get("phone")
        )

        if phone and not phone.startswith("("):
            warnings.append("NON_STANDARD_PHONE_FORMAT")

        email = normalize_email(
            contact.get("email")
        )

        postal_code = (
            record["Zip/Postal Code"]
            or clean_display_name(
                contact.get("postal_code")
            )
        )

        province = resolve_province(
            contact,
            postal_code,
            regions,
        )

        if not province:
            warnings.append("MISSING_PROVINCE")

        if not postal_code:
            warnings.append("MISSING_POSTAL_CODE")

        if not record["Lead source desc"]:
            warnings.append("MISSING_SALES_REP")

        if not record["Account Name"]:
            warnings.append("MISSING_ACCOUNT_NAME")

        if not clean_display_name(contact.get("country")):
            warnings.append("MISSING_COUNTRY")

        if not email and not phone:
            warnings.append("NO_CONTACT_CHANNEL")

        record.update({
            "FirstName": first,
            "LastName": last,
            "Email": email,
            "Title": clean_display_name(
                contact.get("job_title")
            ),
            "Phone": phone,
            "Country": clean_display_name(
                contact.get("country")
            ),
            "City": province,
            "Zip/Postal Code": postal_code,
            "Frozen Market Current Year Segment L1": (
                clean_display_name(
                    contact.get("segment")
                )
                or config.segment
            ),
        })

        if contact["selection_status"] == "REVIEW_ACTIVE_LEAD":

            export_status = "REVIEW_ACTIVE_LEAD"

        elif warnings:

            export_status = "REVIEW_OUTPUT_DATA"

        else:

            export_status = "READY"

        records.append(record)

        audit.append({
            "excel_row": len(records) + 1,
            "account_number": number,
            "account_name": record["Account Name"],
            "contact_name_original": contact.get(
                "contact_name"
            ),
            "selection_status": contact["selection_status"],
            "export_status": export_status,
            "warnings": ", ".join(warnings),
            "source_file": contact.get("_source_file"),
            "source_sheet": contact.get("_source_sheet"),
            "source_row": contact.get("_source_row"),
        })

    # Añadir las cuentas sin contactos al final.

    missing = selection.accounts_without_contacts

    for account in missing.to_dict("records"):

        record = _base_lead(account, config)

        records.append(record)

        audit.append({
            "excel_row": len(records) + 1,
            "account_number": record["Account number"],
            "account_name": record["Account Name"],
            "contact_name_original": "",
            "selection_status": "NO_CONTACT",
            "export_status": "NEEDS_ENRICHMENT",
            "warnings": "NO_CONTACT_AVAILABLE",
            "source_file": account.get("_source_file"),
            "source_sheet": account.get("_source_sheet"),
            "source_row": account.get("_source_row"),
        })

    audit_columns = [
        "excel_row",
        "account_number",
        "account_name",
        "contact_name_original",
        "selection_status",
        "export_status",
        "warnings",
        "source_file",
        "source_sheet",
        "source_row",
    ]

    return LeadGenerationResult(
        leads=pd.DataFrame(
            records,
            columns=LEADS_COLUMNS,
        ),
        audit=pd.DataFrame(
            audit,
            columns=audit_columns,
        ),
    )