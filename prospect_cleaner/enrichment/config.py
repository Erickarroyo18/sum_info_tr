"""Preferencias de campaña y autorización independiente, administrada por TI."""

import hmac
import os
import stat
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .contracts import Contract, Identifier, RequiredTrue, Text, strict_json, utc_now

DEFAULT_MODEL = "gemini-4-hydrogen"
ModelId = Annotated[str, StringConstraints(pattern=r"^gemini-[a-z0-9.-]{1,60}$")]
Domain = Annotated[
    str,
    StringConstraints(
        max_length=253, pattern=r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
    ),
]


def credential_matches(key: str, fingerprint: str):
    return hmac.compare_digest(sha256(key.encode()).hexdigest(), fingerprint)


class Limits(Contract):
    connect_timeout_seconds: int = Field(default=5, ge=1, le=15)
    source_timeout_seconds: int = Field(default=10, ge=1, le=30)
    gemini_timeout_seconds: int = Field(default=45, ge=1, le=90)
    query_timeout_seconds: int = Field(default=90, ge=1, le=180)
    campaign_timeout_seconds: int = Field(default=600, ge=1, le=1800)
    max_attempts: int = Field(default=3, ge=1, le=3)
    max_queries_per_contact: int = Field(default=2, ge=1, le=2)
    max_queries_per_account: int = Field(default=3, ge=1, le=3)
    max_queries_per_campaign: int = Field(default=50, ge=1, le=50)
    max_candidates_per_account: int = Field(default=3, ge=1, le=3)
    max_concurrent_requests: int = Field(default=1, ge=1, le=1)


class Preferences(Limits):
    enabled: bool = False
    provider: Literal["gemini"] = "gemini"
    model: ModelId | None = None
    require_confirmation: RequiredTrue = True
    require_admin_authorization: RequiredTrue = True
    manual_review_required: RequiredTrue = True
    allow_active_lead_alternatives: bool = False
    target_titles: list[Text] = Field(default_factory=list, max_length=20)


class Record(Contract):
    """Ficha curada, de una sola persona. No contiene URL ni HTML."""

    source_id: Identifier
    domain: Domain
    company_name: Text
    contact_name: Text
    country: Text
    job_title: Text | None
    role_context: Text
    verified_on: Text
    access: Literal["AUTHORIZED", "PERSONAL_EXCLUDED", "INACCESSIBLE"]
    work_email: Text | None = None
    phone: Text | None = None
    phone_kind: Literal["DIRECT_WORK", "SWITCHBOARD", "DEPARTMENT", "PRIVATE", "UNKNOWN"] = (
        "UNKNOWN"
    )

    @model_validator(mode="after")
    def verify(self):
        date.fromisoformat(self.verified_on)
        if self.domain.endswith((".local", ".internal", ".localhost", ".lan", ".home")):
            raise ValueError("Dominio reservado")
        return self


class Policy(Contract):
    schema_version: Literal["1.0"]
    authorized: RequiredTrue
    commercial_processing_approved: RequiredTrue
    export_approved: RequiredTrue
    campaign_id: Text
    output_directory: Text
    credential_sha256: Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")]
    valid_through: Text
    retention_days: int = Field(ge=1, le=365)
    max_age_days: int = Field(ge=1, le=365)
    model: ModelId
    limits: Limits
    corporate_domains: dict[Text, list[Domain]]
    institutional_domains: list[Domain] = Field(default_factory=list)
    directory_domains: list[Domain] = Field(default_factory=list)
    records: list[Record] = Field(max_length=5000)

    @model_validator(mode="after")
    def ensure_valid(self):
        if date.fromisoformat(self.valid_through) < utc_now().date():
            raise ValueError("Política vencida")
        if len({r.source_id for r in self.records}) != len(self.records):
            raise ValueError("Identificadores repetidos")
        return self

    def check_directory(self, directory: Path):
        expected = Path(self.output_directory)
        if not expected.is_absolute() or directory.resolve() != expected.resolve(strict=True):
            raise PermissionError
        info = directory.stat()
        if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise PermissionError

    def restrict(self, prefs: Preferences, campaign_id: str) -> Preferences:
        if campaign_id != self.campaign_id or (prefs.model or DEFAULT_MODEL) != self.model:
            raise PermissionError("Campaña o modelo sin autorización")
        limits = {
            key: min(value, getattr(prefs, key)) for key, value in self.limits.model_dump().items()
        }
        return prefs.model_copy(update={**limits, "model": self.model})


def _managed_bytes():
    # No se acepta una ruta del usuario, de la campaña o del entorno.
    if os.name == "nt":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\ProspectCleaner",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as key:
            value, kind = winreg.QueryValueEx(key, "Policy")
            if kind != winreg.REG_SZ:
                raise PermissionError
            return value.encode("utf-8")
    path = Path("/etc").resolve() / "prospect-cleaner" / "policy.json"
    for parent in path.parents:
        info = parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise PermissionError
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        info = os.fstat(f.fileno())
        if info.st_uid != 0 or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o027:
            raise PermissionError
        return f.read(2_000_001)


def load_policy() -> Policy:
    data = _managed_bytes()
    if len(data) > 2_000_000:
        raise PermissionError
    return Policy.model_validate(strict_json(data))
