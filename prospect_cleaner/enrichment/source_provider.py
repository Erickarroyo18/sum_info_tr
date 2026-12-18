"""Directorio local de fichas profesionales autorizadas. No resuelve ni descarga URLs."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Protocol

import phonenumbers

from ..contact_processing import is_excluded_email
from ..normalize import clean_display_name, normalize_email, normalize_phone
from .config import Policy, Record
from .contracts import EnrichmentRequest, Evidence, utc_now
from .provider import Document


def same(left, right):
    return clean_display_name(left).casefold() == clean_display_name(right).casefold()


def safe_context(text):
    # No transportar identificadores, URLs ni canales incrustados en texto.
    return not re.search(
        r"@|://|[<>]|\d{5}|\b001[a-z0-9]+\b|(?:\d[ .()-]*){7}", text, re.IGNORECASE
    )


def region(country):
    key = country.strip().upper()
    return {
        "CANADA": "CA",
        "CAN": "CA",
        "UNITED STATES": "US",
        "USA": "US",
        "MEXICO": "MX",
        "MÉXICO": "MX",
        "UNITED KINGDOM": "GB",
    }.get(key, key)


def work_phone(record):
    if record.phone_kind != "DIRECT_WORK" or not record.phone:
        return None
    code = region(record.country)
    phone = normalize_phone(record.phone)
    if not phone or code not in phonenumbers.SUPPORTED_REGIONS:
        return None
    try:
        parsed = phonenumbers.parse(phone, code)
    except phonenumbers.NumberParseException:
        return None
    if phonenumbers.is_valid_number_for_region(parsed, code):
        return record.phone
    return None


def work_email(record, domains):
    address = normalize_email(record.work_email)
    local, _, domain = address.rpartition("@")
    if not address or is_excluded_email(address) or domain not in domains:
        return None
    if domain in {
        "gmail.com",
        "hotmail.com",
        "yahoo.com",
        "outlook.com",
        "icloud.com",
        "proton.me",
    }:
        return None
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9._+'-]{0,63}", local)
        or ".." in local
        or local.endswith(".")
    ):
        return None
    return address


@dataclass(frozen=True)
class Entry:
    evidence: Evidence
    document: Document
    # Solo en memoria local. El modelo recibe los nombres de los canales.
    channels: dict[str, str]
    ambiguous: bool = False
    invalid_channels: tuple[str, ...] = ()


@dataclass(frozen=True)
class Batch:
    sources: list[Evidence]
    entries: dict[str, Entry]


class SourceProvider(Protocol):
    async def retrieve(self, request: EnrichmentRequest) -> Batch: ...


def classify(record: Record, policy: Policy):
    if record.access != "AUTHORIZED":
        return record.access
    if record.domain in policy.corporate_domains.get(record.company_name, []):
        return "OFFICIAL_CORPORATE"
    if record.domain in policy.institutional_domains:
        return "OFFICIAL_INSTITUTIONAL"
    if record.domain in policy.directory_domains:
        return "NON_OFFICIAL"
    return "UNKNOWN"


class ManagedDirectory:
    def __init__(self, policy: Policy, exclude=None):
        self.policy = policy
        self.exclude = exclude

    async def retrieve(self, request: EnrichmentRequest) -> Batch:
        sources, entries = [], {}
        target = request.target
        records = [
            r
            for r in self.policy.records
            if same(r.company_name, target.company_name)
            and (not target.contact_name or same(r.contact_name, target.contact_name))
        ]
        priority = {
            "OFFICIAL_CORPORATE": 0,
            "OFFICIAL_INSTITUTIONAL": 1,
            "NON_OFFICIAL": 2,
            "UNKNOWN": 3,
        }
        records.sort(key=lambda r: priority.get(classify(r, self.policy), 4))
        names = {}
        for r in records:
            if r.access == "AUTHORIZED":
                name = clean_display_name(r.contact_name).casefold()
                names[name] = names.get(name, 0) + 1
        for r in records:
            kind = classify(r, self.policy)
            if kind == "PERSONAL_EXCLUDED":
                continue
            if len(sources) >= 20:
                break
            age = (utc_now().date() - date.fromisoformat(r.verified_on)).days
            retrieval = "SUCCESS"
            reason = None
            if kind == "INACCESSIBLE":
                retrieval = "INACCESSIBLE"
            elif not 0 <= age <= self.policy.max_age_days or not all(
                safe_context(s)
                for s in (
                    r.contact_name,
                    r.job_title or "",
                    r.role_context,
                    r.country,
                    r.company_name,
                )
            ):
                retrieval = "EXCLUDED"
                reason = (
                    "OUTDATED" if not 0 <= age <= self.policy.max_age_days else "UNSAFE_CONTEXT"
                )
            if retrieval == "SUCCESS" and self.exclude and self.exclude(request, r):
                continue
            evidence = Evidence(
                reason=reason,
                source_id=r.source_id,
                domain=r.domain,
                source_type=kind,
                retrieval_status=retrieval,
                verified_on=r.verified_on,
            )
            sources.append(evidence)
            if retrieval != "SUCCESS":
                continue
            domains = self.policy.corporate_domains.get(r.company_name, [])
            channels = {"phone": work_phone(r), "email": work_email(r, domains)}
            channels = {k: v for k, v in channels.items() if v and k in request.requested_fields}
            if not channels:
                sources[-1] = evidence.model_copy(update={"reason": "NO_VERIFIED_CHANNEL"})
                continue
            doc = Document(
                source_id=r.source_id,
                company_name=r.company_name,
                contact_name=r.contact_name,
                job_title=r.job_title,
                country=r.country,
                role_context=r.role_context,
                available_channels=list(channels),
            )
            ambiguous = names[clean_display_name(r.contact_name).casefold()] > 1
            invalid = tuple(
                key
                for key, value in (("phone", r.phone), ("email", r.work_email))
                if value and key in request.requested_fields and key not in channels
            )
            entries[r.source_id] = Entry(evidence, doc, channels, ambiguous, invalid)
        return Batch(sources, entries)
