import pandas as pd
import pytest

from prospect_cleaner.geography import (
    canadian_province,
    build_postal_regions,
)


@pytest.mark.parametrize(
    "postal,expected",
    [
        ("H2X 1Y4", "Quebec"),
        ("M5V 2T6", "Ontario"),
        ("V6B 1A1", "British Columbia"),
        ("T2P 1J9", "Alberta"),
        ("R3C 1A1", "Manitoba"),
        ("B3H 1Y2", "Nova Scotia"),
        ("Y1A 1A1", "Yukon"),
    ],
)
def test_canadian_province(postal, expected):

    assert canadian_province(
        "CA",
        postal,
    ) == expected


def test_country_alias():

    assert canadian_province(
        "Canada",
        "h2x1y4",
    ) == "Quebec"


def test_invalid_postal():

    assert canadian_province(
        "CA",
        "123456",
    ) == ""


def test_ambiguous_territory():

    assert canadian_province(
        "CA",
        "X0A 1H0",
    ) == ""


def test_foreign_country():

    assert canadian_province(
        "IN",
        "H2X 1Y4",
    ) == ""


def test_missing_postal():

    assert canadian_province(
        "CA",
        pd.NA,
    ) == ""


def test_build_regions():

    contacts = pd.DataFrame([
        {
            "country": "CA",
            "target_postal_code": "H2X 1Y4",
        }
    ])

    regions = build_postal_regions(
        contacts
    )

    assert regions[
        ("ca", "H2X1Y4")
    ] == "Quebec"


def test_explicit_region_priority():

    contacts = pd.DataFrame([
        {
            "country": "CA",
            "target_postal_code": "H2X 1Y4",
        }
    ])

    regions = build_postal_regions(
        contacts,
        explicit_regions={
            ("CA", "H2X 1Y4"): "Québec",
        },
    )

    assert regions[
        ("ca", "H2X1Y4")
    ] == "Québec"