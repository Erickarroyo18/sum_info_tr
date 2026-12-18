"""Única capa de la extensión que transforma DataFrames."""

import asyncio
import os
from collections import Counter
from datetime import timedelta

import pandas as pd

from ..job_title_scoring import normalize_job_title
from ..lead_validation import ActiveLeadIndex
from ..normalize import (
    clean_display_name,
    normalize_email,
    normalize_phone,
    normalize_source,
)
from .config import Preferences, credential_matches, load_policy
from .contracts import Claim
from .provider import PROMPT_VERSION
from .query_builder import build_plan
from .review import prepare, restore
from .service import execute
from .source_provider import ManagedDirectory, region, work_email, work_phone


def _phone_key(value):
    number = normalize_phone(value)
    return number[2:] if number.startswith("+1") and len(number) == 12 else number


def _ready(outcome):
    return {
        (r["account_number"], clean_display_name(r["contact_name_original"]).casefold())
        for r in outcome.generation.audit.to_dict("records")
        if r["export_status"] == "READY"
    }


def _trial(item, raw, current, evaluate):
    """Probar contra el conjunto completo, incluyendo decisiones ya aceptadas."""
    if item.candidate.identity_status != "CORROBORATED":
        return "IDENTITY_REVIEW", None
    task = item.task
    values = {c.field: c.value for c in item.candidate.fields if c.value}
    updated = raw.copy()
    position = task.position
    if position is None:
        position = len(updated)
        row = {
            **values,
            "account_name": task.request.target.company_name,
            "_source_file": "ENRICHMENT",
            "_source_sheet": item.source.source_id,
            "_source_row": position + 1,
        }
        updated = pd.concat(
            [updated, pd.DataFrame([row], columns=updated.columns)], ignore_index=True
        )
    else:
        for field, value in values.items():
            if field not in ("phone", "email") or clean_display_name(raw.iloc[position][field]):
                return "ORIGINAL_CONFLICT", None
            updated.iat[position, updated.columns.get_loc(field)] = value

    # Reutilizar las validaciones incluso antes de la decisión humana.
    result = evaluate(normalize_source(updated))
    row = result.selection.contacts.iloc[position]
    if row["identity_status"] != "MATCHED" or row["resolved_account_number"] != task.account:
        return "ACCOUNT_MISMATCH", None
    others = current.selection.contacts
    if task.position is not None:
        others = others.iloc[[i for i in range(len(others)) if i != position]]
    if "email" in values and others["email_key"].eq(normalize_email(values["email"])).any():
        return "DUPLICATE_EMAIL", None
    if (
        "phone" in values
        and others["phone_key"].map(_phone_key).eq(_phone_key(values["phone"])).any()
    ):
        return "DUPLICATE_PHONE", None
    if (
        (others["resolved_account_number"] == task.account)
        & (others["contact_name_key"] == row["contact_name_key"])
    ).any():
        return "DUPLICATE_OR_HOMONYM", None
    if row["contact_status"] != "CANDIDATE":
        return row["contact_reason"], None
    if row["job_title_status"] not in ("QUALIFIED", "FALLBACK"):
        return row["job_title_status"], None
    if row["lead_validation_status"] != "AVAILABLE":
        return row["lead_validation_status"], None
    if row["selection_status"] != "SELECTED":
        return "CONTACT_LIMIT", None
    if not _ready(current) <= _ready(result):
        return "WOULD_REPLACE_READY", None
    if (task.account, row["contact_name_key"]) not in _ready(result):
        return "REVIEW_OUTPUT_DATA", None
    return "VALIDATED", (updated, result)


def _conflicts(item, record, policy):
    task = item.task
    target = task.request.target
    if target.job_title and normalize_job_title(target.job_title) != normalize_job_title(
        record.job_title
    ):
        yield "job_title", record.job_title
    if target.country and region(target.country) != region(record.country):
        yield "country", record.country
    email = work_email(record, policy.corporate_domains.get(record.company_name, []))
    phone = work_phone(record)
    if task.existing_email and email and task.existing_email != email:
        yield "email", email
    if task.existing_phone and phone and _phone_key(task.existing_phone) != _phone_key(phone):
        yield "phone", phone


def _assess(proposals, raw, baseline, evaluate, policy):
    current = baseline
    rows = []
    counts = Counter()
    records = {r.source_id: r for r in policy.records}
    for item in proposals:
        task = item.task
        original = raw.iloc[task.position] if task.position is not None else {}
        reason, trial = _trial(item, raw, current, evaluate)
        conflicts = list(_conflicts(item, records[item.source.source_id], policy))
        if conflicts:
            reason, trial = "ORIGINAL_CONFLICT", None
        decision = item.decision
        state = {"PENDING": "PENDING", "REJECT": "REJECTED", "APPROVE": "BLOCKED"}[decision.action]
        if decision.action == "APPROVE" and trial:
            raw, current = trial
            state = "APPROVED"
        counts[state] += 1
        if trial and state == "PENDING":
            reason = "MANUAL_REVIEW_REQUIRED"
        claims = item.candidate.fields + [
            Claim(field=k, value=v, status="CONFLICTING", source_ids=[item.source.source_id])
            for k, v in conflicts
        ]
        for claim in claims:
            rows.append(
                {
                    "proposal_id": decision.proposal_id,
                    "request_id": decision.request_id,
                    "company": task.request.target.company_name,
                    "contact": task.request.target.contact_name,
                    "field": claim.field,
                    "original": clean_display_name(original.get(claim.field)),
                    "proposed": claim.value,
                    "field_status": claim.status,
                    "identity": "CONFLICTING" if conflicts else item.candidate.identity_status,
                    "source_id": item.source.source_id,
                    "source_type": item.source.source_type,
                    "domain": item.source.domain,
                    "verified_on": item.source.verified_on,
                    "evidence": claim.source_ids,
                    "reason": reason,
                    "approval": state,
                }
            )
    return current, rows, dict(counts)


def _audit(results):
    rows = []
    for r in results:
        for source in r.sources or [None]:
            rows.append(
                dict(
                    request_id=r.request_id,
                    status=r.status,
                    errors=r.errors,
                    **r.metadata.model_dump(mode="json"),
                    **(source.model_dump() if source else {}),
                )
            )
    return rows


def integrate(options, config, raw, baseline, titles, limit, evaluate, identity_index):
    def skipped(reason):
        return baseline, {"status": "SKIPPED", "reason": reason}, {}, None

    prefs = Preferences.model_validate(options.preferences or {})
    if not prefs.enabled and not options.decisions:
        return skipped("DISABLED")
    if not baseline.complete:
        return skipped("INCOMPLETE_OPEN_OPPORTUNITY_COMPARISON")
    try:
        policy = load_policy()
        prefs = policy.restrict(prefs, config.campaign_id)
        policy.check_directory(config.output_path.parent)
    except (OSError, ValueError):
        return skipped("CHECK_IT_POLICY_MODEL_OR_OUTPUT")

    # Una cuenta puede ser elegible por número pero ambigua por nombre.
    accounts = [
        row
        for row in baseline.selection.accounts_summary.to_dict("records")
        if identity_index.resolve(
            row["account_name_key"], row["account_name_review_key"]
        ).account_number
        == row["account_number_key"]
    ]
    plan = build_plan(
        accounts,
        baseline.selection.contacts.to_dict("records"),
        titles,
        prefs,
        limit,
    )
    if not plan.tasks:
        return skipped("NO_TARGETS")
    results = []
    template = None
    stale = 0
    if options.decisions:
        proposals, stale, created = asyncio.run(
            restore(options.decisions, plan, policy, ManagedDirectory(policy))
        )
    else:
        if not options.confirm(plan.describe(prefs)):
            return baseline, None, {}, None
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            return skipped("MISSING_CREDENTIALS")
        if not credential_matches(key, policy.credential_sha256):
            return skipped("CHECK_CREDENTIALS")
        # Revalidar tras una espera interactiva y minimizar la información enviada.
        if load_policy() != policy:
            return skipped("IT_POLICY_CHANGED")
        policy.check_directory(config.output_path.parent)
        active = ActiveLeadIndex(baseline.validation.active_leads)
        known = {
            (r["account_name_key"], r["contact_name_key"])
            for r in baseline.selection.contacts.to_dict("records")
        }
        numbers = {t.request.request_id: t.account for t in plan.tasks}

        def unnecessary(request, record):
            name = clean_display_name(record.contact_name).casefold()
            company = clean_display_name(record.company_name).casefold()
            if request.query_type == "DISCOVER_CONTACTS" and (company, name) in known:
                return True
            return bool(
                active.find_matches(
                    {
                        "contact_name_key": name,
                        "resolved_account_number": numbers[request.request_id],
                        "target_account_name": company,
                        "email_key": normalize_email(record.work_email),
                    }
                )
            )

        source = ManagedDirectory(policy, exclude=unnecessary)
        from .gemini_client import GeminiClient

        client = GeminiClient(prefs.model, prefs.connect_timeout_seconds, policy.credential_sha256)
        results = asyncio.run(execute(plan, prefs, source, client))
        proposals, template, created = prepare(plan, results, config.campaign_id)

    current, rows, states = _assess(proposals, raw, baseline, evaluate, policy)
    tokens = [r.metadata.total_tokens for r in results if r.metadata.total_tokens is not None]

    summary = {
        "prompt_version": PROMPT_VERSION,
        "status": "LOCAL_REVIEW" if options.decisions else "PLAN_PROCESSED",
        "model": prefs.model,
        "queries": len(results),
        "attempts": sum(r.metadata.attempts for r in results),
        "reported_tokens": sum(tokens) if tokens else None,
        "statuses": dict(Counter(r.status for r in results)),
        "errors": dict(Counter(e for r in results for e in r.errors)),
        "proposals": states,
        "obsolete_decisions": stale,
        "delete_by": (created + timedelta(days=policy.retention_days)).isoformat(),
    }
    sheets = {"Resumen_Enriquecimiento": pd.DataFrame([summary])}
    if results:
        sheets["Auditoria_Enriquecimiento"] = pd.DataFrame(_audit(results))
    if rows:
        sheets["Propuestas_Enriquecimiento"] = pd.DataFrame(rows)
    return current, summary, sheets, template
