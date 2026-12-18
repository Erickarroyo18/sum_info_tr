"""Puertos asíncronos. El proveedor de análisis no ve el catálogo privado."""

from dataclasses import dataclass
from typing import Protocol

from .contracts import (
    Channel,
    Contract,
    EnrichmentRequest,
    Extraction,
    Identifier,
    Text,
)

PROMPT_VERSION = "1.0"


class Document(Contract):
    source_id: Identifier
    company_name: Text
    contact_name: Text
    job_title: Text | None
    country: Text
    role_context: Text
    available_channels: list[Channel]


@dataclass(frozen=True)
class Reply:
    extraction: Extraction
    total_tokens: int | None = None


class Provider(Protocol):
    name: str

    async def extract(
        self, request: EnrichmentRequest, documents: list[Document], timeout: float
    ) -> Reply: ...


class ProviderError(Exception):
    def __init__(self, status, code, *, transient=False, retry_after=0, fatal=False, tokens=None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.transient = transient
        self.retry_after = retry_after
        self.fatal = fatal
        self.tokens = tokens
