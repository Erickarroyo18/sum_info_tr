"""Contratos locales. Solo Extraction se deriva de texto producido por el modelo."""

import json
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


def require_true(value):
    if value is not True:
        raise ValueError("Se requiere autorización expresa")
    return True


RequiredTrue = Annotated[Literal[True], BeforeValidator(require_true)]
Text = Annotated[
    str,
    StringConstraints(
        min_length=1, max_length=240, pattern=r"^[^\x00-\x1f\x7f-\x9f\ufffe\uffff]+$"
    ),
]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
Channel = Literal["email", "phone"]
FieldName = Literal["contact_name", "job_title", "country", "email", "phone"]
Status = Literal[
    "FOUND",
    "PARTIAL",
    "NOT_FOUND",
    "AMBIGUOUS",
    "REVIEW_REQUIRED",
    "TIMEOUT",
    "FAILED",
    "BLOCKED",
    "SKIPPED",
    "RATE_LIMITED",
    "BUDGET_EXCEEDED",
    "INVALID_RESPONSE",
]
FieldStatus = Literal[
    "FOUND",
    "NOT_FOUND",
    "UNVERIFIED",
    "CONFLICTING",
    "NON_OFFICIAL",
    "OUTDATED",
    "INVALID",
]
SourceType = Literal[
    "OFFICIAL_CORPORATE",
    "OFFICIAL_INSTITUTIONAL",
    "NON_OFFICIAL",
    "UNKNOWN",
    "PERSONAL_EXCLUDED",
    "INACCESSIBLE",
]


def utc_now():
    return datetime.now(UTC)


def strict_json(raw):
    def unique(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError("Clave JSON repetida")
        return obj

    return json.loads(raw, object_pairs_hook=unique)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


class Target(Contract):
    company_name: Text
    contact_name: Text | None
    job_title: Text | None
    country: Text | None


class EnrichmentRequest(Contract):
    schema_version: Literal["1.0"] = "1.0"
    request_id: Identifier
    query_type: Literal["COMPLETE_CONTACT", "DISCOVER_CONTACTS"]
    target: Target
    requested_fields: list[FieldName] = Field(min_length=1, max_length=5)
    target_titles: list[Text] = Field(default_factory=list, max_length=20)
    max_candidates: int = Field(ge=1, le=3)

    @model_validator(mode="after")
    def consistent(self):
        complete = self.query_type == "COMPLETE_CONTACT"
        if complete != bool(self.target.contact_name) or (complete and self.max_candidates != 1):
            raise ValueError("Objetivo incoherente")
        fields = set(self.requested_fields)
        if len(fields) != len(self.requested_fields) or not fields.intersection({"email", "phone"}):
            raise ValueError("Campos incoherentes")
        if complete and fields - {"email", "phone"}:
            raise ValueError("Solo se completan canales")
        return self


class Finding(Contract):
    # Un identificador representa una ficha de una sola persona.
    source_id: Identifier
    contact_name: Text
    job_title: Text | None
    company_name: Text
    channels: list[Channel] = Field(max_length=2)


class Extraction(Contract):
    outcome: Literal["MATCH", "AMBIGUOUS", "CONFLICTING", "NOT_FOUND", "BLOCKED"]
    findings: list[Finding] = Field(max_length=3)

    @model_validator(mode="after")
    def check_findings(self):
        ids = {item.source_id for item in self.findings}
        if len(ids) != len(self.findings) or any(
            len(set(f.channels)) != len(f.channels) for f in self.findings
        ):
            raise ValueError("Evidencia duplicada")
        if (self.outcome == "MATCH" and not ids) or (
            self.outcome in ("NOT_FOUND", "BLOCKED") and ids
        ):
            raise ValueError("Respuesta incoherente")
        return self


class Evidence(Contract):
    source_id: Identifier
    source_type: SourceType
    retrieval_status: Literal["SUCCESS", "INACCESSIBLE", "EXCLUDED"]
    reason: Identifier | None = None
    domain: Text | None
    verified_on: Text | None


class Claim(Contract):
    field: FieldName
    value: Text | None
    status: FieldStatus
    source_ids: list[Identifier] = Field(max_length=3)

    @model_validator(mode="after")
    def evidence_required(self):
        if self.value is not None and not self.source_ids:
            raise ValueError("Falta evidencia")
        if self.status == "FOUND" and self.value is None:
            raise ValueError("Falta el valor")
        return self


class Candidate(Contract):
    candidate_id: Identifier
    identity_status: Literal["CORROBORATED", "AMBIGUOUS", "CONFLICTING"]
    requires_manual_review: RequiredTrue = True
    fields: list[Claim] = Field(min_length=1, max_length=5)


class Metadata(Contract):
    provider: Literal["gemini", "simulation", "local"]
    model: Text
    attempts: int = Field(ge=0, le=3)
    duration_ms: int = Field(ge=0)
    total_tokens: int | None = Field(ge=0)
    executed_at: datetime = Field(default_factory=utc_now)


class EnrichmentResult(Contract):
    schema_version: Literal["1.0"] = "1.0"
    request_id: Identifier
    status: Status
    contacts: list[Candidate] = Field(default_factory=list, max_length=3)
    sources: list[Evidence] = Field(default_factory=list, max_length=20)
    errors: list[Identifier] = Field(default_factory=list, max_length=10)
    metadata: Metadata


class Decision(Contract):
    proposal_id: Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")]
    request_id: Identifier
    source_id: Identifier
    channels: list[Channel] = Field(min_length=1, max_length=2)
    action: Literal["PENDING", "APPROVE", "REJECT"]


class Decisions(Contract):
    schema_version: Literal["1.0"]
    campaign_id: Text
    created_at: Text
    decisions: list[Decision] = Field(min_length=1, max_length=150)

    @model_validator(mode="after")
    def unique(self):
        if len({d.proposal_id for d in self.decisions}) != len(self.decisions):
            raise ValueError("Decisiones repetidas")
        return self
