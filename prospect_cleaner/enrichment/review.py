"""Decisiones por candidato. El archivo editable no aporta valores de contacto."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .contracts import (
    Candidate,
    Decision,
    Decisions,
    Evidence,
    Extraction,
    Finding,
    strict_json,
    utc_now,
)
from .query_builder import Task
from .response_validator import digest, validate


@dataclass(frozen=True)
class Proposal:
    task: Task
    candidate: Candidate
    source: Evidence
    decision: Decision


def proposal(task, candidate, sources, campaign_id, created_at):
    channels = [f.field for f in candidate.fields if f.value and f.field in ("email", "phone")]
    if not channels:
        return None
    source_id = next(f.source_ids[0] for f in candidate.fields if f.value)
    source = next(s for s in sources if s.source_id == source_id)
    proposal_id = digest(
        [
            campaign_id,
            task.account,
            task.position,
            task.existing_email,
            task.existing_phone,
            created_at,
            candidate.candidate_id,
        ]
    )
    decision = Decision(
        proposal_id=proposal_id,
        request_id=task.request.request_id,
        source_id=source_id,
        channels=channels,
        action="PENDING",
    )
    return Proposal(task, candidate, source, decision)


def prepare(plan, results, campaign_id):
    created = utc_now().isoformat()
    proposals = []
    for task, result in zip(plan.tasks, results, strict=True):
        for candidate in result.contacts:
            item = proposal(task, candidate, result.sources, campaign_id, created)
            if item:
                proposals.append(item)
    editable = [p.decision for p in proposals if p.candidate.identity_status == "CORROBORATED"]
    template = None
    if editable:
        template = Decisions(
            schema_version="1.0", campaign_id=campaign_id, created_at=created, decisions=editable
        ).model_dump()
    return proposals, template, datetime.fromisoformat(created)


async def restore(path, plan, policy, source):
    """Volver a obtener la evidencia administrada, sin confiar en valores del Excel."""
    with path.open("rb") as f:
        raw = f.read(128001)
    if len(raw) > 128000:
        raise ValueError("Archivo demasiado grande")
    review = Decisions.model_validate(strict_json(raw))
    date = datetime.fromisoformat(review.created_at)
    if (
        review.campaign_id != policy.campaign_id
        or date.tzinfo != UTC
        or not timedelta() <= utc_now() - date < timedelta(days=policy.retention_days)
    ):
        raise ValueError("Decisiones fuera de vigencia")
    tasks = {t.request.request_id: t for t in plan.tasks}
    proposals = []
    stale = 0
    for decision in review.decisions:
        task = tasks.get(decision.request_id)
        if not task:
            stale += 1
            continue
        batch = await source.retrieve(task.request)
        entry = batch.entries.get(decision.source_id)
        if not entry or not set(decision.channels) <= set(entry.channels):
            stale += 1
            continue
        doc = entry.document
        finding = Finding(
            source_id=doc.source_id,
            contact_name=doc.contact_name,
            company_name=doc.company_name,
            job_title=doc.job_title,
            channels=decision.channels,
        )
        _, candidates = validate(
            task.request, Extraction(outcome="MATCH", findings=[finding]), batch
        )
        expected = proposal(
            task, candidates[0], batch.sources, policy.campaign_id, review.created_at
        )
        if not expected or expected.decision.proposal_id != decision.proposal_id:
            stale += 1
            continue
        proposals.append(Proposal(task, candidates[0], entry.evidence, decision))
    return proposals, stale, date
