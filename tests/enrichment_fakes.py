"""Solo para pruebas sin acceso a red."""

from datetime import UTC, datetime

from prospect_cleaner.enrichment.config import DEFAULT_MODEL, Policy
from prospect_cleaner.enrichment.contracts import Extraction, Finding
from prospect_cleaner.enrichment.provider import Reply


def record(**changes):
    return {
        "source_id": "ref1",
        "company_name": "No Contacts Company",
        "domain": "example.org",
        "contact_name": "Alex Example",
        "country": "Canada",
        "job_title": "Director",
        "role_context": "Director of tax operations",
        "verified_on": datetime.now(UTC).date().isoformat(),
        "access": "AUTHORIZED",
        "work_email": "alex@example.org",
        "phone": "+15145550123",
        "phone_kind": "DIRECT_WORK",
    } | changes


def policy(*records, **changes):
    return Policy.model_validate(
        {
            "schema_version": "1.0",
            "authorized": True,
            "commercial_processing_approved": True,
            "export_approved": True,
            "output_directory": "/restricted",
            "credential_sha256": "0" * 64,
            "campaign_id": "test_campaign",
            "valid_through": "2099-01-01",
            "retention_days": 15,
            "max_age_days": 90,
            "model": DEFAULT_MODEL,
            "limits": {},
            "corporate_domains": {
                "No Contacts Company": ["example.org"],
                "ACME Inc.": ["example.net"],
            },
            "records": list(records) or [record()],
        }
        | changes
    )


class FakeProvider:
    name = "simulation"

    def __init__(self, *events):
        self.calls = []
        self.events = list(events)

    async def extract(self, request, documents, timeout):
        self.calls.append((request, documents, timeout))
        if self.events:
            event = self.events.pop(0)
            if isinstance(event, BaseException):
                raise event
            return event
        return Reply(
            Extraction(
                outcome="MATCH",
                findings=[
                    Finding(
                        source_id=d.source_id,
                        contact_name=d.contact_name,
                        job_title=d.job_title,
                        company_name=d.company_name,
                        channels=d.available_channels,
                    )
                    for d in documents[: request.max_candidates]
                ],
            ),
            12,
        )


class FakeSource:
    def __init__(self, batch):
        self.calls = 0
        self.batch = batch

    async def retrieve(self, request):
        self.calls += 1
        if isinstance(self.batch, BaseException):
            raise self.batch
        return self.batch
