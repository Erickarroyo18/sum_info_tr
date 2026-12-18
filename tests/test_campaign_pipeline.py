import json

import pandas as pd
import pytest

from openpyxl import Workbook, load_workbook

from prospect_cleaner.config import (
    CampaignConfig,
    SourceConfig,
)

from prospect_cleaner.job_title_scoring import (
    JobTitlePolicy,
)

from prospect_cleaner.lead_generation import (
    LeadOutputConfig,
    LeadGenerationResult,
)

from prospect_cleaner.pipeline import (
    process_campaign,
    _protect_incomplete_comparison,
)


@pytest.fixture
def campaign(tmp_path):

    input_path = tmp_path / "inputs.xlsx"

    workbook = Workbook()

    # Accounts.
    accounts = workbook.active
    accounts.title = "Accounts"

    accounts.append([
        "AE#1",
        "SP Costumen#",
        "SP Costumer Name",
        "Código postal",
    ])

    accounts.append([
        "Sales Rep A",
        "100123",
        "ACME Inc.",
        "H2X 1Y4",
    ])

    accounts.append([
        "Sales Rep B",
        "100456",
        "Open Company",
        "H3A 1B1",
    ])

    accounts.append([
        "Sales Rep C",
        "100789",
        "No Contacts Company",
        "H4A 1A1",
    ])

    # Open Opps.
    opportunities = workbook.create_sheet(
        "Open Opps"
    )

    opportunities.append([
        "Account Name",
        "Opportunity Name",
        "Stage",
    ])

    opportunities.append([
        "Open Company",
        "Subscription",
        "Open",
    ])

    # Contacts.
    contacts = workbook.create_sheet(
        "Contacts"
    )

    contacts.append([
        "Primary Contact",
        "Contact: Email",
        "Account Name",
        "Contact: Direct Phone",
        "Contact: Title",
        "Country",
        "City",
        "Zip/Postal Code",
        "Account ID",
        "Frozen Market Current Year Segment L1",
    ])

    contacts.append([
        "JOHN SMITH",
        "john@example.com",
        "ACME Inc.",
        "5145550123",
        "Director",
        "Canada",
        "Montreal",
        "H2X 1Y4",
        "001ABC123",
        "Corporate",
    ])

    contacts.append([
        "ALICE JONES",
        "alice@example.com",
        "ACME Inc.",
        "5145550124",
        "Manager",
        "Canada",
        "Montreal",
        "H2X 1Y4",
        "001ABC123",
        "Corporate",
    ])

    # Active Leads.
    active_leads = workbook.create_sheet(
        "active leads"
    )

    active_leads.append([
        "SAP Account Number",
        "First Name",
        "Last Name",
        "Email",
        "Company / Account",
    ])

    active_leads.append([
        "100123",
        "Alice",
        "Jones",
        "alice@example.com",
        "ACME Inc.",
    ])

    workbook.save(input_path)
    workbook.close()

    return CampaignConfig(
        campaign_id="test_campaign",

        sources={
            "accounts": SourceConfig(
                path=input_path,
                sheet="Accounts",

                columns={
                    "account_number": "SP Costumen#",
                    "account_name": "SP Costumer Name",
                    "account_owner": "AE#1",
                    "postal_code": "Código postal",
                },
            ),

            "opportunities": SourceConfig(
                path=input_path,
                sheet="Open Opps",

                columns={
                    "account_name": "Account Name",
                    "opportunity_name": (
                        "Opportunity Name"
                    ),
                    "stage": "Stage",
                },
            ),

            "contacts": SourceConfig(
                path=input_path,
                sheet="Contacts",

                columns={
                    "contact_name": "Primary Contact",
                    "email": "Contact: Email",
                    "account_name": "Account Name",
                    "phone": "Contact: Direct Phone",
                    "job_title": "Contact: Title",
                    "country": "Country",
                    "city": "City",
                    "postal_code": "Zip/Postal Code",
                    "account_id": "Account ID",
                    "segment": (
                        "Frozen Market Current Year "
                        "Segment L1"
                    ),
                },
            ),

            "active_leads": SourceConfig(
                path=input_path,
                sheet="active leads",

                columns={
                    "account_number": "SAP Account Number",
                    "first_name": "First Name",
                    "last_name": "Last Name",
                    "email": "Email",
                    "account_name": "Company / Account",
                },
            ),
        },

        output_path=(
            tmp_path / "outputs" / "LEADS.xlsx"
        ),

        opportunities_are_open_only=True,
    )


@pytest.fixture
def policy():

    return JobTitlePolicy(
        rules=(),
        minimum_score=60,
        allow_fallback=True,
    )


def run_campaign(
    campaign,
    policy,
    max_contacts=3,
):

    return process_campaign(
        config=campaign,

        job_title_policy=policy,

        output_config=LeadOutputConfig(
            segment="Corporate",
        ),

        postal_regions={
            ("Canada", "H2X 1Y4"): "Québec",
        },

        max_contacts_per_account=max_contacts,
    )


def test_complete_pipeline(campaign, policy):

    result = run_campaign(
        campaign,
        policy,
        max_contacts=1,
    )

    assert result.output_path.exists()
    assert result.report_path.exists()

    assert result.eligible_count == 2
    assert result.excluded_count == 1

    assert result.ready_count == 1
    assert result.comparison_complete is True

    assert (
        result.report["leads"]["needs_enrichment"]
        == 1
    )


def test_pipeline_lead_values(campaign, policy):

    result = run_campaign(
        campaign,
        policy,
        max_contacts=1,
    )

    workbook = load_workbook(
        result.output_path
    )

    sheet = workbook["LEADS_READY"]

    assert sheet.max_row == 2

    assert sheet["A2"].value == "John"
    assert sheet["B2"].value == "Smith"
    assert sheet["C2"].value == "john@example.com"
    assert sheet["D2"].value == "100123"
    assert sheet["E2"].value == "ACME Inc."
    assert sheet["G2"].value == "(514) 555-0123"
    assert sheet["I2"].value == "Québec"
    assert sheet["J2"].value == "H2X 1Y4"
    assert sheet["K2"].value == "Sales Rep A"

    workbook.close()


def test_pipeline_active_lead_review(
    campaign,
    policy,
):

    result = run_campaign(
        campaign,
        policy,
    )

    assert result.ready_count == 1

    assert (
        result.report["leads"]["review_active_lead"]
        == 1
    )

    workbook = load_workbook(
        result.output_path
    )

    sheet = workbook["LEADS"]

    alice_row = next(
        row
        for row in sheet.iter_rows(min_row=2)
        if row[2].value == "alice@example.com"
    )

    assert alice_row[0].fill.fgColor.rgb.endswith(
        "FFFF00"
    )

    workbook.close()


def test_pipeline_json_report(campaign, policy):

    result = run_campaign(
        campaign,
        policy,
    )

    with result.report_path.open(
        encoding="utf-8"
    ) as file:
        report = json.load(file)

    assert report["campaign_id"] == "test_campaign"

    assert report["accounts"]["input"] == 3

    assert report["contacts"]["input"] == 2

    assert report["active_leads"]["input"] == 1

    assert len(report["sources"]) == 4

    assert report == result.report


def test_pipeline_determinism(campaign, policy):

    first = run_campaign(campaign, policy)

    workbook = load_workbook(first.output_path)

    first_rows = list(
        workbook["LEADS"].values
    )

    workbook.close()

    second = run_campaign(campaign, policy)

    workbook = load_workbook(second.output_path)

    second_rows = list(
        workbook["LEADS"].values
    )

    workbook.close()

    assert first_rows == second_rows

    assert (
        first.report["accounts"]
        == second.report["accounts"]
    )

    assert (
        first.report["leads"]
        == second.report["leads"]
    )


def test_incomplete_comparison_requires_review():

    generation = LeadGenerationResult(
        leads=pd.DataFrame([
            {"FirstName": "John"},
        ]),

        audit=pd.DataFrame([
            {
                "excel_row": 2,
                "export_status": "READY",
            },
        ]),
    )

    result = _protect_incomplete_comparison(
        generation,
        comparison_complete=False,
    )

    assert result.audit.iloc[0]["export_status"] == (
        "REVIEW_OUTPUT_DATA"
    )

    assert result.audit.iloc[0]["pipeline_warning"] == (
        "INCOMPLETE_OPEN_OPPORTUNITY_COMPARISON"
    )

    # El resultado original permanece intacto.
    assert generation.audit.iloc[0]["export_status"] == (
        "READY"
    )


def test_invalid_contact_limit(campaign, policy):

    with pytest.raises(
        ValueError,
        match="entre 1 y 3",
    ):
        run_campaign(
            campaign,
            policy,
            max_contacts=4,
        )

def test_cli_end_to_end(
    campaign,
    tmp_path,
    capsys,
):

    from prospect_cleaner.cli import main

    campaign_path = tmp_path / "campaign.json"

    manifest = {
        "campaign_id": campaign.campaign_id,

        "output_path": str(
            campaign.output_path
        ),

        "opportunities_are_open_only": True,

        "sources": {
            role: {
                "path": str(source.path),
                "sheet": source.sheet,
                "header_row": 1,
                "columns": source.columns,
            }
            for role, source in campaign.sources.items()
        },
    }

    campaign_path.write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    policy_path = tmp_path / "job_title_rules.json"

    policy_path.write_text(
        json.dumps({
            "rules": [],
            "minimum_score": 60,
            "excluded_terms": [],
            "allow_fallback": True,
        }),
        encoding="utf-8",
    )

    postal_path = tmp_path / "postal_regions.csv"

    postal_path.write_text(
        "country,postal_code,province\n"
        "Canada,H2X 1Y4,Québec\n",
        encoding="utf-8",
    )

    settings_path = tmp_path / "campaign.settings.json"

    settings_path.write_text(
        json.dumps({
            "job_title_policy": "job_title_rules.json",
            "postal_regions": "postal_regions.csv",
            "max_contacts_per_account": 1,
            "output_fields": {
                "segment": "Corporate",
            },
        }),
        encoding="utf-8",
    )

    exit_code = main([
        "--campaign",
        str(campaign_path),
    ])

    captured = capsys.readouterr()

    assert exit_code == 0

    result = json.loads(captured.out)

    assert result["accounts"]["eligible"] == 2
    assert result["leads"]["ready"] == 1

    assert campaign.output_path.exists()


def test_multiple_active_lead_sheets(campaign, policy):
    from dataclasses import replace

    from prospect_cleaner.io_utils import load_campaign_sources

    original_source = campaign.sources["active_leads"]
    with_source = load_workbook(original_source.path)
    try:
        extra_sheet = with_source.create_sheet("Active leads 2")

        extra_sheet.append([
            "SAP Account Number",
            "First Name",
            "Last Name",
            "Email",
            "Company / Account",
        ])

        extra_sheet.append([
            "100123",
            "John",
            "Smith",
            "john@example.com",
            "ACME Inc.",
        ])

        with_source.save(original_source.path)
    finally:
        with_source.close()

    sources = dict(campaign.sources)

    sources["active_leads"] = replace(
        original_source,
        additional_sheets=("Active leads 2",),
    )

    updated_campaign = replace(
        campaign,
        sources=sources,
    )

    active = load_campaign_sources(updated_campaign)["active_leads"]

    assert len(active.raw) == 2
    assert len(active.data) == 2
    assert active.data["_source_sheet"].tolist() == [
        "active leads",
        "Active leads 2",
    ]
    assert active.data["_source_row"].tolist() == [2, 2]
    assert active.data.index.is_unique
    assert [detail["rows"] for detail in active.sheet_details] == [1, 1]
    assert active.data["email"].tolist() == [
        "alice@example.com",
        "john@example.com",
    ]

    result = run_campaign(
        updated_campaign,
        policy,
        max_contacts=1,
    )

    assert result.report["active_leads"]["input"] == 2
    assert result.report["active_leads"]["validation_statuses"].get(
        "ACTIVE_LEAD", 0
    ) == 2
    assert result.ready_count == 0
    assert result.report["sources"]["active_leads"]["sheets"] == [
        "active leads",
        "Active leads 2",
    ]