"""Control de procedencia. Los únicos canales aceptables provienen de la ficha local."""

import json
from hashlib import sha256

from ..job_title_scoring import normalize_job_title
from .contracts import Candidate, Claim, EnrichmentRequest, Extraction
from .provider import ProviderError
from .source_provider import Batch, region, same


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def validate(request: EnrichmentRequest, extraction: Extraction, batch: Batch):
    if len(extraction.findings) > request.max_candidates:
        raise ProviderError("INVALID_RESPONSE", "TOO_MANY_CANDIDATES")
    if extraction.outcome == "BLOCKED":
        return "BLOCKED", []
    if extraction.outcome == "NOT_FOUND":
        return "NOT_FOUND", []
    candidates = []
    status = "FOUND" if extraction.outcome == "MATCH" else "AMBIGUOUS"
    for finding in extraction.findings:
        entry = batch.entries.get(finding.source_id)
        if (
            not entry
            or entry.evidence.retrieval_status != "SUCCESS"
            or entry.evidence not in batch.sources
        ):
            raise ProviderError("INVALID_RESPONSE", "UNKNOWN_SOURCE")
        doc = entry.document
        target = request.target
        if not (
            same(doc.company_name, target.company_name)
            and finding.company_name == doc.company_name
            and finding.contact_name == doc.contact_name
            and finding.job_title == doc.job_title
            and set(finding.channels) <= set(entry.channels)
        ):
            raise ProviderError("INVALID_RESPONSE", "UNSUPPORTED_CLAIM")
        identity = "CORROBORATED"
        if entry.ambiguous or extraction.outcome == "AMBIGUOUS":
            identity = "AMBIGUOUS"
        if (
            extraction.outcome == "CONFLICTING"
            or (target.contact_name and not same(doc.contact_name, target.contact_name))
            or (target.country and region(target.country) != region(doc.country))
            or (
                target.job_title
                and normalize_job_title(target.job_title) != normalize_job_title(doc.job_title)
            )
        ):
            identity = "CONFLICTING"
        fields = []
        values = {
            "contact_name": doc.contact_name,
            "country": doc.country,
            "job_title": doc.job_title,
            **{k: entry.channels[k] for k in finding.channels},
        }
        for field in request.requested_fields:
            value = values.get(field)
            state = "FOUND"
            if not value:
                state = "INVALID" if field in entry.invalid_channels else "NOT_FOUND"
            elif identity != "CORROBORATED":
                state = "CONFLICTING"
            elif entry.evidence.source_type == "NON_OFFICIAL":
                state = "NON_OFFICIAL"
            elif entry.evidence.source_type == "UNKNOWN":
                state = "UNVERIFIED"
            fields.append(
                Claim(
                    field=field,
                    value=value,
                    status=state,
                    source_ids=[doc.source_id] if value else [],
                )
            )
        if identity != "CORROBORATED":
            status = "AMBIGUOUS"
        elif status != "AMBIGUOUS" and entry.evidence.source_type != "OFFICIAL_CORPORATE":
            status = "REVIEW_REQUIRED"
        elif status == "FOUND" and any(c.value is None for c in fields):
            status = "PARTIAL"
        candidates.append(
            Candidate(
                candidate_id=digest(
                    [
                        request.model_dump(exclude={"max_candidates"}),
                        entry.evidence.model_dump(),
                        doc.model_dump(),
                        [c.model_dump() for c in fields],
                        identity,
                    ]
                ),
                identity_status=identity,
                fields=fields,
            )
        )
    return status, candidates
