import asyncio

import pytest

pytest.importorskip("pydantic", minversion="2.10")
pytest.importorskip("phonenumbers")
from enrichment_fakes import FakeProvider, FakeSource, policy

from prospect_cleaner.enrichment.config import DEFAULT_MODEL, Preferences
from prospect_cleaner.enrichment.provider import ProviderError
from prospect_cleaner.enrichment.query_builder import Plan, build_plan
from prospect_cleaner.enrichment.service import execute
from prospect_cleaner.enrichment.source_provider import ManagedDirectory
from prospect_cleaner.job_title_scoring import JobTitlePolicy


def setup(**kwargs):
    prefs = Preferences(enabled=True, model=DEFAULT_MODEL, **kwargs)
    account = {
        "account_name": "No Contacts Company",
        "account_number_key": "100123",
        "review_contacts": 0,
        "selected_contacts": 0,
    }
    plan = build_plan([account], [], None, prefs, 3)
    return plan, prefs, ManagedDirectory(policy())


def test_priority_and_minimal_data():
    _, prefs, _ = setup()
    accounts = [
        {
            "account_name": f"Corp {i}",
            "account_number_key": str(i),
            "review_contacts": int(i == 3),
            "selected_contacts": int(i == 2),
        }
        for i in range(4)
    ]
    contact = {
        "resolved_account_number": "0",
        "contact_name_key": "a b",
        "contact_name": "A B",
        "identity_status": "MATCHED",
        "contact_status": "NEEDS_ENRICHMENT",
        "contactability": "NONE",
        "sales": "private",
        "account_id": "001abc",
    }
    known = contact | {
        "resolved_account_number": "2",
        "contactability": "PHONE_ONLY",
        "phone_key": "123456789",
        "selection_status": "SELECTED",
        "contact_status": "CANDIDATE",
    }
    plan = build_plan(
        accounts,
        [known, contact, contact, known | {"email_key": "x@y.test"}],
        JobTitlePolicy((), 60, allow_fallback=True),
        prefs,
        3,
    )
    assert [t.account for t in plan.tasks] == ["0", "0", "1", "2"]
    assert plan.tasks[-1].request.requested_fields == ["email"]
    assert not any(
        s in str([t.request for t in plan.tasks]) for s in ("private", "001abc", "123456789")
    )
    assert (
        build_plan(accounts, [], None, Preferences(allow_active_lead_alternatives=True), 3)
        .tasks[-1]
        .account
        == "3"
    )


def test_retries(monkeypatch):
    delays = []

    async def wait(s):
        delays.append(s)

    monkeypatch.setattr(asyncio, "sleep", wait)
    provider = FakeProvider(
        *[ProviderError("RATE_LIMITED", "HTTP_429", transient=True, retry_after=5)] * 4
    )
    (result,) = asyncio.run(execute(*setup(), provider))
    assert delays == [5, 5]
    assert result.status == "RATE_LIMITED" and result.metadata.attempts == 3
    assert len(provider.calls) == 3


def test_budget():
    plan, prefs, src = setup(max_queries_per_campaign=1)
    provider = FakeProvider()
    results = asyncio.run(execute(Plan(1, 1, plan.tasks * 2), prefs, src, provider))
    assert [r.status for r in results] == ["FOUND", "BUDGET_EXCEEDED"]
    assert len(provider.calls) == 1
    assert "alex@" not in str(provider.calls)


def test_circuit_breaker():
    plan, prefs, src = setup()
    provider = FakeProvider(*[ValueError("hidden")] * 3)
    results = asyncio.run(execute(Plan(1, 1, plan.tasks * 4), prefs, src, provider))
    assert results[-1].errors == ["CIRCUIT_OPEN"] and "hidden" not in str(results)


@pytest.mark.parametrize(
    "event,status",
    [
        (TimeoutError(), "TIMEOUT"),
        (ValueError(), "FAILED"),
        (KeyboardInterrupt(), "SKIPPED"),
        (ProviderError("BLOCKED", "AUTH", fatal=True), "BLOCKED"),
    ],
)
def test_recovery(event, status):
    plan, prefs, src = setup(max_attempts=1)
    (result,) = asyncio.run(execute(plan, prefs, src, FakeProvider(event)))
    assert result.status == status
    (result,) = asyncio.run(execute(plan, prefs, FakeSource(TimeoutError()), FakeProvider()))
    assert result.status == "TIMEOUT" and result.metadata.attempts == 0


def test_source_deadline_and_global_deadline():
    class Slow:
        async def retrieve(self, request):
            await asyncio.sleep(5)
            raise AssertionError

    plan, prefs, _ = setup(campaign_timeout_seconds=1)
    client = FakeProvider()
    results = asyncio.run(execute(Plan(1, 1, plan.tasks * 2), prefs, Slow(), client))
    assert [r.status for r in results] == ["TIMEOUT", "TIMEOUT"]
    assert not client.calls


def test_refuse_costly_retry():
    provider = FakeProvider(
        ProviderError("RATE_LIMITED", "HTTP_429", transient=True, retry_after=3600)
    )
    (result,) = asyncio.run(execute(*setup(), provider))
    assert result.status == "RATE_LIMITED" and len(provider.calls) == 1


def test_no_retries_invalid_response():
    provider = FakeProvider(ProviderError("INVALID_RESPONSE", "BAD_JSON", tokens=13))
    (result,) = asyncio.run(execute(*setup(), provider))
    assert result.status == "INVALID_RESPONSE" and result.metadata.attempts == 1
    assert result.metadata.total_tokens == 13
