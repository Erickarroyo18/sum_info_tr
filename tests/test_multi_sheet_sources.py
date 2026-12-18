import json

import pytest

from prospect_cleaner.config import SourceConfig, load_campaign_config


def test_additional_sheets_normalized(tmp_path):
    config = SourceConfig(
        path=tmp_path / "data.xlsx",
        sheet="Active leads",
        additional_sheets=["Active leads 2"],
    )

    assert config.additional_sheets == ("Active leads 2",)
    assert config.all_sheets == ("Active leads", "Active leads 2")


def test_duplicate_primary_sheet(tmp_path):
    with pytest.raises(ValueError, match="duplicados"):
        SourceConfig(
            path=tmp_path / "data.xlsx",
            sheet="Active leads",
            additional_sheets=("ACTIVE LEADS",),
        )


def test_duplicate_additional_sheets(tmp_path):
    with pytest.raises(ValueError, match="duplicados"):
        SourceConfig(
            path=tmp_path / "data.xlsx",
            sheet="Active leads",
            additional_sheets=("Active leads 2", "Active leads 2"),
        )


def test_csv_rejects_additional_sheets(tmp_path):
    with pytest.raises(ValueError, match="CSV no tienen hojas"):
        SourceConfig(
            path=tmp_path / "data.csv",
            additional_sheets=("Active leads 2",),
        )


def test_invalid_additional_sheets(tmp_path):
    with pytest.raises(ValueError, match="additional_sheets"):
        SourceConfig(
            path=tmp_path / "data.xlsx",
            sheet="Active leads",
            additional_sheets="Active leads 2",
        )


def make_manifest():
    return {
        "campaign_id": "test_campaign",
        "output_path": "LEADS.xlsx",
        "opportunities_are_open_only": True,
        "sources": {
            "accounts": {
                "path": "data.xlsx",
                "sheet": "Accounts",
            },
            "opportunities": {
                "path": "data.xlsx",
                "sheet": "Open Opps",
            },
            "contacts": {
                "path": "data.xlsx",
                "sheet": "Contacts",
            },
            "active_leads": {
                "path": "data.xlsx",
                "sheet": "Active leads",
                "additional_sheets": ["Active leads 2"],
            },
        },
    }


def test_json_additional_sheets(tmp_path):
    path = tmp_path / "campaign.json"

    path.write_text(
        json.dumps(make_manifest()),
        encoding="utf-8",
    )

    config = load_campaign_config(path)

    assert config.sources["active_leads"].all_sheets == (
        "Active leads",
        "Active leads 2",
    )


def test_other_sources_reject_additional_sheets(tmp_path):
    manifest = make_manifest()

    manifest["sources"]["contacts"]["additional_sheets"] = [
        "Contacts 2",
    ]

    path = tmp_path / "campaign.json"

    path.write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="solo están soportadas"):
        load_campaign_config(path)