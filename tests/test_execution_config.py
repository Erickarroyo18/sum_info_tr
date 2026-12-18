import json

import pytest

from prospect_cleaner.config import (
    load_campaign_execution_config,
    load_postal_regions,
)

from prospect_cleaner.cli import main


@pytest.fixture
def settings(tmp_path):

    campaign_path = tmp_path / "campaign.json"

    policy_path = tmp_path / "job_title_rules.json"

    policy_path.write_text(
        "{}",
        encoding="utf-8",
    )

    settings_path = tmp_path / "campaign.settings.json"

    data = {
        "job_title_policy": "job_title_rules.json",
        "postal_regions": None,
        "max_contacts_per_account": 3,
        "output_fields": {
            "segment": "Corporate",
        },
    }

    settings_path.write_text(
        json.dumps(data),
        encoding="utf-8",
    )

    return campaign_path, settings_path, data


def test_load_execution_settings(settings):

    campaign_path, _, _ = settings

    config = load_campaign_execution_config(
        campaign_path
    )

    assert config.max_contacts_per_account == 3

    assert config.postal_regions_path is None

    assert config.output_fields["segment"] == (
        "Corporate"
    )

    assert config.job_title_policy_path.is_absolute()


def test_invalid_contact_limit(settings):

    campaign_path, path, data = settings

    data["max_contacts_per_account"] = 4

    path.write_text(
        json.dumps(data),
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="entre 1 y 3",
    ):
        load_campaign_execution_config(
            campaign_path
        )


def test_unknown_output_fields(settings):

    campaign_path, path, data = settings

    data["output_fields"]["invalid_field"] = "value"

    path.write_text(
        json.dumps(data),
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="Campos de salida desconocidos",
    ):
        load_campaign_execution_config(
            campaign_path
        )


def test_missing_policy(settings):

    campaign_path, path, data = settings

    data["job_title_policy"] = "missing.json"

    path.write_text(
        json.dumps(data),
        encoding="utf-8",
    )

    with pytest.raises(FileNotFoundError):

        load_campaign_execution_config(
            campaign_path
        )


def test_postal_regions_preserve_identifiers(tmp_path):

    path = tmp_path / "postal.csv"

    path.write_text(
        "country,postal_code,province\n"
        "Test Country,00123,Test Province\n",
        encoding="utf-8",
    )

    result = load_postal_regions(path)

    assert result[
        ("test country", "00123")
    ] == "Test Province"


def test_duplicate_postal_regions(tmp_path):

    path = tmp_path / "postal.csv"

    path.write_text(
        "country,postal_code,province\n"
        "Canada,H2X 1Y4,Province A\n"
        "CANADA,H2X1Y4,Province B\n",
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="Código postal duplicado",
    ):
        load_postal_regions(path)


def test_cli_missing_campaign(tmp_path, capsys):

    exit_code = main([
        "--campaign",
        str(tmp_path / "missing.json"),
    ])

    captured = capsys.readouterr()

    assert exit_code == 1

    assert "ERROR:" in captured.err