"""Un ciclo por campaña. Cada intento consume cuota antes de iniciar la llamada."""

import asyncio
import random
from collections import Counter
from dataclasses import dataclass, field
from time import monotonic

from .config import Preferences
from .contracts import EnrichmentResult, Metadata
from .provider import Provider, ProviderError
from .query_builder import Plan, Task
from .response_validator import validate
from .source_provider import SourceProvider


@dataclass
class Budget:
    deadline: float
    calls: int = 0
    accounts: Counter = field(default_factory=Counter)
    people: Counter = field(default_factory=Counter)
    candidates: Counter = field(default_factory=Counter)
    failures: int = 0
    stop: str = ""


async def _query(
    task: Task, prefs: Preferences, source: SourceProvider, client: Provider, budget: Budget
):
    start = monotonic()
    deadline = min(budget.deadline, start + prefs.query_timeout_seconds)
    request = task.request
    attempts = 0
    tokens = None
    sources, errors = [], []

    def finish(status, contacts=None):
        return EnrichmentResult(
            request_id=request.request_id,
            status=status,
            contacts=contacts or [],
            sources=sources,
            errors=errors,
            metadata=Metadata(
                model=prefs.model,
                provider=client.name if attempts else "local",
                attempts=attempts,
                total_tokens=tokens,
                duration_ms=int((monotonic() - start) * 1000),
            ),
        )

    person = (task.account, (request.target.contact_name or "").casefold())

    def exhausted():
        return (
            budget.calls >= prefs.max_queries_per_campaign
            or budget.accounts[task.account] >= prefs.max_queries_per_account
            or (
                task.position is not None and budget.people[person] >= prefs.max_queries_per_contact
            )
        )

    if budget.stop:
        errors.append(budget.stop)
        return finish("SKIPPED")
    if start >= deadline:
        return finish("TIMEOUT")
    remaining = prefs.max_candidates_per_account - budget.candidates[task.account]
    if exhausted() or remaining <= 0:
        return finish("BUDGET_EXCEEDED")
    request = request.model_copy(update={"max_candidates": min(request.max_candidates, remaining)})
    try:
        async with asyncio.timeout(min(prefs.source_timeout_seconds, deadline - start)):
            batch = await source.retrieve(request)
        sources = batch.sources
    except TimeoutError:
        errors.append("SOURCE_TIMEOUT")
        return finish("TIMEOUT")
    except Exception:
        errors.append("SOURCE_ERROR")
        return finish("FAILED")
    if not batch.entries:
        errors.append("NO_USABLE_EVIDENCE")
        return finish("BLOCKED" if sources else "SKIPPED")
    docs = [e.document for e in batch.entries.values()]
    maximum = prefs.max_attempts
    if task.position is not None:
        maximum = min(maximum, prefs.max_queries_per_contact)
    while attempts < maximum:
        timeout = min(deadline - monotonic(), prefs.gemini_timeout_seconds)
        if timeout <= 0:
            return finish("TIMEOUT")
        if exhausted():
            return finish("BUDGET_EXCEEDED")
        budget.calls += 1
        budget.accounts[task.account] += 1
        if task.position is not None:
            budget.people[person] += 1
        attempts += 1
        try:
            async with asyncio.timeout(timeout):
                reply = await client.extract(request, docs, timeout)
            if reply.total_tokens is not None:
                tokens = (tokens or 0) + reply.total_tokens
            state, contacts = validate(request, reply.extraction, batch)
            budget.candidates[task.account] += len(contacts)
            return finish(state, contacts)
        except (KeyboardInterrupt, asyncio.CancelledError):
            budget.stop = "CANCELLED"
            errors.append(budget.stop)
            return finish("SKIPPED")
        except TimeoutError:
            failure = ProviderError("TIMEOUT", "REQUEST_TIMEOUT", transient=True)
        except ProviderError as exc:
            failure = exc
        except Exception:
            failure = ProviderError("FAILED", "PROVIDER_ERROR")
        if failure.tokens is not None:
            tokens = (tokens or 0) + failure.tokens
        errors.append(failure.code)
        if failure.fatal:
            budget.stop = failure.code
        if not failure.transient or attempts >= maximum or exhausted():
            if failure.status == "RATE_LIMITED":
                budget.stop = "RATE_LIMITED"
            return finish(failure.status)
        delay = max(failure.retry_after, 2 ** (attempts - 1) + random.uniform(0, 0.5))
        if delay >= deadline - monotonic():
            if failure.status == "RATE_LIMITED":
                budget.stop = "RATE_LIMITED"
            return finish(failure.status)
        try:
            await asyncio.sleep(delay)
        except (KeyboardInterrupt, asyncio.CancelledError):
            budget.stop = "CANCELLED"
            errors.append(budget.stop)
            return finish("SKIPPED")


async def execute(plan: Plan, prefs: Preferences, source: SourceProvider, client: Provider):
    budget = Budget(monotonic() + prefs.campaign_timeout_seconds)
    results = []
    for task in plan.tasks:
        try:
            result = await _query(task, prefs, source, client, budget)
        except (KeyboardInterrupt, asyncio.CancelledError):
            budget.stop = "CANCELLED"
            result = await _query(task, prefs, source, client, budget)
        results.append(result)
        if result.status in ("TIMEOUT", "FAILED", "INVALID_RESPONSE"):
            budget.failures += 1
            if budget.failures >= 3:
                budget.stop = "CIRCUIT_OPEN"
        elif result.status != "SKIPPED":
            budget.failures = 0
    return results
