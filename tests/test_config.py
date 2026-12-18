import json
from dataclasses import dataclass
import pytest

from prospect_cleaner.config import (
    SourceConfig,
    load_campaign_config,
)

@pytest.fixture
def campaign_data():
    return {
        "campaign_id": "test_campaign",
        "opportunities_are_open_only": True,
        "output_path": "outputs/LEADS.xlsx",
        "sources": {
            name: {
                "path": "inputs/datos.xlsx",
                "sheet": name,
                "header_row": 1,
            }
            for name in (
                "accounts",
                "opportunities",
                "contacts",
                "active_leads",
            )
        },
    }


def write_config(tmp_path, data):
    path = tmp_path / "campaign.json"

    path.write_text(
        json.dumps(data),
        encoding="utf-8",
    )

    return path


def test_load_campaign(tmp_path, campaign_data):
    path = write_config(tmp_path, campaign_data)
    config = load_campaign_config(path)

    assert config.campaign_id == "test_campaign"
    assert len(config.sources) == 4
    assert config.opportunities_are_open_only is True


def test_relative_paths(tmp_path, campaign_data):
    path = write_config(tmp_path, campaign_data)
    config = load_campaign_config(path)

    assert config.output_path == (
        tmp_path / "outputs/LEADS.xlsx"
    )

    assert config.get_source("accounts").path == (
        tmp_path / "inputs/datos.xlsx"
    )


def test_missing_source(tmp_path, campaign_data):
    del campaign_data["sources"]["contacts"]

    path = write_config(tmp_path, campaign_data)

    with pytest.raises(ValueError, match="Fuentes faltantes"):
        load_campaign_config(path)


def test_unknown_source(tmp_path, campaign_data):
    campaign_data["sources"]["zoominfo"] = {
        "path": "zoominfo.xlsx",
        "sheet": "ZoomInfo",
    }

    path = write_config(tmp_path, campaign_data)

    with pytest.raises(ValueError, match="Fuentes desconocidas"):
        load_campaign_config(path)


def test_invalid_header_row(tmp_path):
    with pytest.raises(ValueError):
        SourceConfig(
            path=tmp_path / "accounts.xlsx",
            sheet="Accounts",
            header_row=0,
        )


def test_missing_excel_sheet(tmp_path):
    with pytest.raises(ValueError):
        SourceConfig(
            path=tmp_path / "accounts.xlsx",
        )


def test_csv_without_sheet(tmp_path):
    config = SourceConfig(
        path=tmp_path / "accounts.csv",
    )

    assert config.sheet is None


def test_skiprows(tmp_path):
    config = SourceConfig(
        path=tmp_path / "accounts.xlsx",
        sheet="Accounts",
        header_row=3,
    )

    assert config.skiprows == 2


def test_unknown_internal_column(tmp_path, campaign_data):
    campaign_data["sources"]["accounts"]["columns"] = {
        "invented_field": "Account Name",
    }

    path = write_config(tmp_path, campaign_data)

    with pytest.raises(ValueError, match="Campos internos desconocidos"):
        load_campaign_config(path)


def test_prevent_overwriting_input(tmp_path, campaign_data):
    campaign_data["output_path"] = "inputs/datos.xlsx"

    path = write_config(tmp_path, campaign_data)

    with pytest.raises(ValueError, match="sobrescribir"):
        load_campaign_config(path)