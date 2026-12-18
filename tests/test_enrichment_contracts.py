import pytest

pytest.importorskip("pydantic", minversion="2.10")
from prospect_cleaner.enrichment.contracts import (
    EnrichmentRequest,
    Extraction,
    strict_json,
)


@pytest.mark.parametrize(
    "raw",
    [
        '{"outcome":"MATCH","findings":[]}',
        '{"outcome":"NOT_FOUND","findings":[], "extra":true}',
        '{"outcome":"NOT_FOUND","findings":"[]"}',
        '{"outcome":"NOT_FOUND","outcome":"AMBIGUOUS","findings":[]}',
        "null",
        "{",
        "{}",
    ],
)
def test_strict(raw):
    with pytest.raises(ValueError):
        Extraction.model_validate(strict_json(raw))


def test_wire_contract():
    data = {
        "request_id": "r1",
        "query_type": "COMPLETE_CONTACT",
        "target": {
            "company_name": "Test",
            "contact_name": "Alex Example",
            "job_title": None,
            "country": None,
        },
        "requested_fields": ["phone"],
        "max_candidates": 1,
    }
    req = EnrichmentRequest(**data)
    assert EnrichmentRequest.model_validate_json(req.model_dump_json()) == req
    for invalid in (
        {"max_candidates": True},
        {"account_id": "001"},
        {"requested_fields": ["sales"]},
    ):
        with pytest.raises(ValueError):
            EnrichmentRequest(**(data | invalid))


def test_policy_restricts_and_fake_client():
    import asyncio

    from enrichment_fakes import FakeProvider, policy

    from prospect_cleaner.enrichment.config import Preferences
    from prospect_cleaner.enrichment.provider import Document

    p = policy(limits={"max_queries_per_campaign": 2})
    assert p.restrict(Preferences(), "test_campaign").max_queries_per_campaign == 2
    with pytest.raises(PermissionError):
        p.restrict(Preferences(), "other")
    with pytest.raises(ValueError):
        Preferences(enabled=1)
    with pytest.raises(ValueError):
        policy(valid_through="2000-01-01")
    doc = Document(
        source_id="s1",
        company_name="A",
        contact_name="A B",
        job_title=None,
        country="CA",
        role_context="Admin",
        available_channels=["email"],
    )
    req = EnrichmentRequest(
        request_id="r1",
        query_type="DISCOVER_CONTACTS",
        target={"company_name": "A", "contact_name": None, "job_title": None, "country": None},
        requested_fields=["contact_name", "email"],
        max_candidates=1,
    )
    assert (
        asyncio.run(FakeProvider().extract(req, [doc], 1)).extraction.findings[0].source_id == "s1"
    )


def test_checked_in_json_schemas():
    import json
    from pathlib import Path

    from prospect_cleaner.enrichment.schemas import schemas

    for name, schema in schemas():
        path = Path(__file__).resolve().parents[1] / "docs" / "schemas" / name
        assert json.loads(path.read_text(encoding="utf-8")) == schema


def test_authorization_is_strict():
    from enrichment_fakes import policy

    for false_grant in (1, "true", False, None):
        with pytest.raises(ValueError):
            policy(authorized=false_grant)


def test_example_preferences():
    import json
    from pathlib import Path

    from prospect_cleaner.enrichment.config import Preferences

    path = Path(__file__).resolve().parents[1] / "campaigns" / "enrichment.example.settings.json"
    assert not Preferences.model_validate(json.loads(path.read_text())["online_enrichment"]).enabled
