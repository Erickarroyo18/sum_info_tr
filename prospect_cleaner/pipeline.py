import json
import os
import tempfile

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pandas import DataFrame

from .config import CampaignConfig
from .io_utils import load_campaign_sources
from .normalize import normalize_source
from .cleaning import clean_normalized_accounts

from .identity_resolution import (
    AccountIdentityIndex,
    resolve_account_references,
    resolve_contacts,
)

from .matching import exclude_resolved_open_accounts
from .contact_processing import ContactProcessingResult, process_contacts

from .job_title_scoring import (
    JobTitlePolicy,
    score_contacts,
)

from .lead_validation import (
    LeadValidationResult,
    validate_against_active_leads,
)

from .lead_selection import LeadSelectionResult, select_leads

from .lead_generation import (
    LeadOutputConfig,
    LeadGenerationResult,
    generate_leads,
)

from .geography import build_postal_regions

from .excel_formatter import write_lead_workbook


@dataclass
class CampaignPipelineResult:
    """
    Resultado final de una campaña.
    """

    output_path: Path
    report_path: Path
    report: dict

    @property
    def ready_count(self):
        return self.report["leads"]["ready"]

    @property
    def eligible_count(self):
        return self.report["accounts"]["eligible"]

    @property
    def excluded_count(self):
        return self.report["accounts"]["excluded"]

    @property
    def comparison_complete(self):
        return self.report["comparison_complete"]

    @property
    def eligible_comparison_complete(self):
        return self.report[
            "eligible_comparison_complete"
        ]


def _count_statuses(frame, column):
    """
    Genera estadísticas por estado.
    """

    if column not in frame.columns:
        return {}

    counts = frame[column].value_counts(
        dropna=False
    )

    return dict(
        sorted(
            (str(key), int(value))
            for key, value in counts.items()
        )
    )


def _comparison_complete_for_eligible(
    exclusion,
    allow_unmatched=False,
):
    """
    Determina si las oportunidades pendientes
    representan un riesgo para las cuentas elegibles.

    Una coincidencia ambigua que ya fue aislada
    en Accounts no bloquea automáticamente el
    procesamiento de las demás cuentas.

    Las oportunidades sin coincidencia solo pueden
    considerarse externas cuando se autoriza
    expresamente esa política.
    """

    eligible_numbers = set(
        exclusion.eligible["account_number_key"]
    )

    unresolved = exclusion.unresolved_opportunities

    for row in unresolved.to_dict("records"):

        identity_status = row["identity_status"]

        if identity_status == "MATCHED":

            candidates = (
                row["resolved_account_number"],
            )

        else:

            candidates = row[
                "candidate_account_numbers"
            ]

        # Las cuentas candidatas deben haber
        # quedado excluidas o en revisión.
        if candidates:

            if any(
                number in eligible_numbers
                for number in candidates
            ):
                return False

            continue

        # Oportunidades sin relación identificada,
        # permitidas únicamente por política explícita.
        if (
            allow_unmatched
            and identity_status == "UNMATCHED"
            and row.get("account_name_status") == "VALID"
        ):
            continue

        # Identidad insuficiente o inválida.
        return False

    return True


def _protect_incomplete_comparison(
    generation,
    comparison_complete,
):
    """
    Impide aprobar Leads cuando la comparación
    relevante para las cuentas elegibles es incompleta.
    """

    if comparison_complete:
        return generation

    audit = generation.audit.copy()

    ready_mask = audit["export_status"].eq(
        "READY"
    )

    audit["pipeline_warning"] = ""

    audit.loc[
        ready_mask,
        "export_status"
    ] = "REVIEW_OUTPUT_DATA"

    audit.loc[
        ready_mask,
        "pipeline_warning"
    ] = "INCOMPLETE_OPEN_OPPORTUNITY_COMPARISON"

    return LeadGenerationResult(
        leads=generation.leads,
        audit=audit,
    )


def _write_campaign_report(path, report):
    """
    Escribe el reporte JSON mediante una
    operación atómica.
    """

    path = Path(path)

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".json",
            dir=path.parent,
            delete=False,
        ) as temporary:

            temporary_path = Path(
                temporary.name
            )

            json.dump(
                report,
                temporary,
                ensure_ascii=False,
                indent=2,
            )

        os.replace(
            temporary_path,
            path,
        )

    finally:

        if (
            temporary_path is not None
            and temporary_path.exists()
        ):
            temporary_path.unlink()

    return path


@dataclass
class _Evaluation:
    processed: ContactProcessingResult
    scored: DataFrame
    validation: LeadValidationResult
    selection: LeadSelectionResult
    regions: dict
    generation: LeadGenerationResult
    complete: bool


def _evaluate(contacts, identity_index, exclusion, job_title_policy, active_leads,
              max_contacts_per_account, postal_regions, output_config, allow_unmatched_outside_campaign):
    """Misma ruta de validación para originales, propuestas y decisiones."""
    # =========================================
    # 5. Resolución de identidad de Contacts
    # =========================================

    resolved_contacts = resolve_contacts(
        contacts,
        identity_index,
    )

    # =========================================
    # 6. Procesamiento de Contacts
    # =========================================

    contact_result = process_contacts(
        exclusion.accounts,
        resolved_contacts,
    )

    # =========================================
    # 7. Calificación por Job Title
    # =========================================

    scored_contacts = score_contacts(
        contact_result.contacts,
        job_title_policy,
    )

    # =========================================
    # 8. Validación contra Active Leads
    # =========================================

    validation = validate_against_active_leads(
        scored_contacts,
        active_leads,
    )

    # =========================================
    # 9. Selección de contactos
    # =========================================

    selection = select_leads(
        exclusion.eligible,
        validation.contacts,
        max_contacts_per_account=(
            max_contacts_per_account
        ),
    )

    # =========================================
    # 10. Resolución geográfica
    # =========================================

    effective_postal_regions = build_postal_regions(
        selection.contacts,
        explicit_regions=postal_regions,
    )

    # =========================================
    # 11. Generar Leads
    # =========================================

    generation = generate_leads(
        selection,
        config=output_config,
        postal_regions=effective_postal_regions,
    )

    eligible_comparison_complete = (
        _comparison_complete_for_eligible(
            exclusion,
            allow_unmatched=(
                allow_unmatched_outside_campaign
            ),
        )
    )

    generation = _protect_incomplete_comparison(
        generation,
        eligible_comparison_complete,
    )

    return _Evaluation(contact_result, scored_contacts, validation, selection,
                       effective_postal_regions, generation, eligible_comparison_complete)


def process_campaign(
    config: CampaignConfig,
    job_title_policy: JobTitlePolicy,
    output_config: LeadOutputConfig | None = None,
    postal_regions=None,
    max_contacts_per_account=3,
    allow_unmatched_outside_campaign=False,
    enrichment=None,
):
    """
    Ejecuta el pipeline completo de una campaña.
    """

    if (
        type(max_contacts_per_account) is not int
        or not 1 <= max_contacts_per_account <= 3
    ):
        raise ValueError(
            "Se deben seleccionar entre 1 y 3 "
            "contactos por cuenta."
        )

    if type(
        allow_unmatched_outside_campaign
    ) is not bool:

        raise ValueError(
            "La política de oportunidades externas "
            "debe ser booleana."
        )

    output_config = (
        output_config or LeadOutputConfig()
    )

    # =========================================
    # 1. Entrada y validación
    # =========================================

    sources = load_campaign_sources(config)

    # =========================================
    # 2. Normalización
    # =========================================

    normalized = {
        role: normalize_source(source.data)
        for role, source in sources.items()
    }

    # =========================================
    # 3. Limpieza de Accounts
    # =========================================

    accounts = clean_normalized_accounts(
        normalized["accounts"],
        raw=sources["accounts"].raw,
    )

    # =========================================
    # 4. Resolución y exclusión de Open Opps
    # =========================================

    identity_index = AccountIdentityIndex(
        accounts
    )

    resolved_opportunities = (
        resolve_account_references(
            normalized["opportunities"],
            identity_index,
        )
    )

    exclusion = exclude_resolved_open_accounts(
        accounts,
        resolved_opportunities,
        all_are_open=(
            config.opportunities_are_open_only
        ),
    )

    def evaluate(contacts):
        return _evaluate(contacts, identity_index, exclusion, job_title_policy,
                         normalized["active_leads"], max_contacts_per_account,
                         postal_regions, output_config, allow_unmatched_outside_campaign)

    outcome = evaluate(normalized["contacts"])
    external_report, external_sheets, review = None, {}, None
    if enrichment is not None:
        from .enrichment.runner import run_optional

        outcome, external_report, external_sheets, review = run_optional(
            enrichment, config, sources["contacts"].data, outcome,
            job_title_policy, max_contacts_per_account, evaluate, identity_index,
        )

    contact_result = outcome.processed
    scored_contacts = outcome.scored
    selection = outcome.selection
    validation = outcome.validation
    generation = outcome.generation
    effective_postal_regions = outcome.regions
    eligible_comparison_complete = outcome.complete

    # =========================================
    # 12. Reporte
    # =========================================

    export_counts = _count_statuses(
        generation.audit,
        "export_status",
    )

    report = {
        "campaign_id": config.campaign_id,

        "executed_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "comparison_complete": bool(
            exclusion.comparison_complete
        ),

        "eligible_comparison_complete": bool(
            eligible_comparison_complete
        ),

        "allow_unmatched_outside_campaign": (
            allow_unmatched_outside_campaign
        ),

        "opportunities_are_open_only": (
            config.opportunities_are_open_only
        ),

        "max_contacts_per_account": (
            max_contacts_per_account
        ),

        "sources": {
            role: {
                "path": str(
                    config.sources[role].path
                ),
                "sheet": config.sources[role].sheet,
                "sheets": list(config.sources[role].all_sheets),
                "rows": len(source.raw),
                "columns": source.mapping,
                "sheet_details": source.sheet_details,
            }
            for role, source in sources.items()
        },

        "accounts": {
            "input": len(accounts),

            "eligible": len(
                exclusion.eligible
            ),

            "excluded": len(
                exclusion.excluded
            ),

            "review": len(
                exclusion.review
            ),

            "invalid": len(
                exclusion.invalid
            ),

            "duplicates": len(
                exclusion.duplicates
            ),
        },

        "opportunities": {
            "input": len(
                normalized["opportunities"]
            ),

            "unresolved": len(
                exclusion.unresolved_opportunities
            ),

            "statuses": _count_statuses(
                exclusion.opportunities,
                "opportunity_status",
            ),

            "unresolved_identity_statuses": (
                _count_statuses(
                    exclusion.unresolved_opportunities,
                    "identity_status",
                )
            ),
        },

        "contacts": {
            "input": len(
                normalized["contacts"]
            ),

            "statuses": _count_statuses(
                contact_result.contacts,
                "contact_status",
            ),
        },

        "job_titles": _count_statuses(
            scored_contacts,
            "job_title_status",
        ),

        "active_leads": {
            "input": len(
                normalized["active_leads"]
            ),

            "validation_statuses": _count_statuses(
                validation.contacts,
                "lead_validation_status",
            ),
        },

        "selection": {
            "selected": len(
                selection.selected
            ),

            "review": len(
                selection.review
            ),

            "alternatives": len(
                selection.alternatives
            ),

            "accounts_without_contacts": len(
                selection.accounts_without_contacts
            ),
        },

        "geography": {
            "postal_regions_available": len(
                effective_postal_regions
            ),
        },

        "leads": {
            "total_rows": len(
                generation.leads
            ),

            "ready": export_counts.get(
                "READY",
                0,
            ),

            "review_active_lead": (
                export_counts.get(
                    "REVIEW_ACTIVE_LEAD",
                    0,
                )
            ),

            "review_output_data": (
                export_counts.get(
                    "REVIEW_OUTPUT_DATA",
                    0,
                )
            ),

            "needs_enrichment": (
                export_counts.get(
                    "NEEDS_ENRICHMENT",
                    0,
                )
            ),
        },
    }

    # =========================================
    # 13. Hojas de auditoría
    # =========================================

    extra_sheets = {
        "Auditoria_Accounts": (
            exclusion.accounts
        ),

        "Auditoria_Open_Opps": (
            exclusion.opportunities
        ),

        "Evidencia_Open_Opps": (
            exclusion.evidence
        ),

        "Open_Opps_Sin_Resolver": (
            exclusion.unresolved_opportunities
        ),

        "Auditoria_Contacts": (
            validation.contacts
        ),

        "Evidencia_Active_Leads": (
            validation.evidence
        ),

        "Seleccion_Contactos": (
            selection.contacts
        ),

        "Resumen_Cuentas": (
            selection.accounts_summary
        ),
    }

    # =========================================
    # 14. Exportación
    # =========================================

    if external_report is not None:
        report["enrichment"] = external_report
        extra_sheets.update(external_sheets)

    output_path = write_lead_workbook(
        config.output_path,
        generation,
        extra_sheets=extra_sheets,
    )

    report_path = output_path.with_suffix(
        ".report.json"
    )

    report["output_path"] = str(
        output_path.resolve()
    )

    if review is not None:
        from uuid import uuid4
        review_path = output_path.with_suffix(f".review-{uuid4().hex}.json")
        try:
            _write_campaign_report(review_path, review)
            report["enrichment"]["review_path"] = str(review_path)
        except OSError:
            report["enrichment"]["review_error"] = "WRITE_FAILED"

    _write_campaign_report(
        report_path,
        report,
    )

    return CampaignPipelineResult(
        output_path=output_path.resolve(),
        report_path=report_path.resolve(),
        report=report,
    )