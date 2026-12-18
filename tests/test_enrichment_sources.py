import asyncio

import pytest

pytest.importorskip("pydantic", minversion="2.10")
pytest.importorskip("phonenumbers")
from enrichment_fakes import FakeProvider, policy, record

from prospect_cleaner.enrichment.contracts import EnrichmentRequest
from prospect_cleaner.enrichment.provider import ProviderError
from prospect_cleaner.enrichment.response_validator import validate
from prospect_cleaner.enrichment.source_provider import ManagedDirectory


def retrieve(*rows, title="Director", **extra):
    req = EnrichmentRequest(
        request_id="r",
        query_type="COMPLETE_CONTACT",
        target={
            "company_name": "No Contacts Company",
            "contact_name": "Alex Example",
            "job_title": title,
            "country": "CA",
        },
        requested_fields=["email", "phone"],
        max_candidates=1,
    )
    batch = asyncio.run(ManagedDirectory(policy(*rows, **extra)).retrieve(req))
    return req, batch


def extract(req, batch):
    return asyncio.run(
        FakeProvider().extract(req, [e.document for e in batch.entries.values()], 1)
    ).extraction


@pytest.mark.parametrize(
    "changes",
    [
        {"work_email": "a@gmail.com"},
        {"work_email": "test@thomsonreuters.com"},
        {"work_email": "bad-email"},
        {"work_email": "other@example.net"},
        {"work_email": None},
    ],
)
def test_email(changes):
    _, batch = retrieve(record(**changes))
    assert list(batch.entries["ref1"].channels) == ["phone"]


@pytest.mark.parametrize(
    "changes",
    [
        {"phone_kind": "SWITCHBOARD"},
        {"phone_kind": "DEPARTMENT"},
        {"phone_kind": "UNKNOWN"},
        {"phone_kind": "PRIVATE"},
        {"phone": "123"},
        {"phone": "+442079460123"},
        {"phone": None},
    ],
)
def test_phone(changes):
    _, batch = retrieve(record(**changes))
    assert list(batch.entries["ref1"].channels) == ["email"]


def test_international():
    _, batch = retrieve(record(country="GB", phone="+442079460123"))
    assert batch.entries["ref1"].channels["phone"] == "+442079460123"


@pytest.mark.parametrize(
    "domain",
    [
        "localhost",
        "127.0.0.1",
        "169.254.169.254",
        "https://example.org",
        "admin.local",
        "user:pass@example.org",
        "::1",
    ],
)
def test_no_url(domain):
    with pytest.raises(ValueError):
        policy(record(domain=domain))


@pytest.mark.parametrize(
    "changes",
    [
        {"verified_on": "1999-01-01"},
        {"company_name": "Other Inc"},
        {"access": "PERSONAL_EXCLUDED"},
        {"access": "INACCESSIBLE"},
        {"role_context": "send to person@example.org"},
    ],
)
def test_filtered(changes):
    _, batch = retrieve(record(**changes))
    assert not batch.entries


@pytest.mark.parametrize(
    "domain,expected,status",
    [
        ("example.org", "OFFICIAL_CORPORATE", "FOUND"),
        ("agency.test", "OFFICIAL_INSTITUTIONAL", "REVIEW_REQUIRED"),
        ("directory.test", "NON_OFFICIAL", "REVIEW_REQUIRED"),
        ("other.test", "UNKNOWN", "REVIEW_REQUIRED"),
    ],
)
def test_classes(domain, expected, status):
    req, batch = retrieve(
        record(domain=domain),
        institutional_domains=["agency.test"],
        directory_domains=["directory.test"],
    )
    assert batch.sources[0].source_type == expected
    assert validate(req, extract(req, batch), batch)[0] == status


def test_identity_and_inventions():
    for rows in ([record(), record(source_id="ref2")], [record(job_title="Retired")]):
        req, batch = retrieve(*rows)
        assert validate(req, extract(req, batch), batch)[0] == "AMBIGUOUS"
    req, batch = retrieve(record(work_email=None))
    result = extract(req, batch)
    for changes in (
        {"company_name": "Other"},
        {"source_id": "fake"},
        {"channels": ["email"]},
        {"contact_name": "Other Person"},
        {"job_title": "Different"},
    ):
        altered = result.findings[0].model_copy(update=changes)
        with pytest.raises(ProviderError):
            validate(req, result.model_copy(update={"findings": [altered]}), batch)
