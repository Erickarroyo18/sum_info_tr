import argparse
import json
import sys

from pathlib import Path

from .config import (
    load_campaign_config,
    load_campaign_execution_config,
    load_postal_regions,
)

from .job_title_scoring import (
    load_job_title_policy,
)

from .lead_generation import LeadOutputConfig

from .pipeline import process_campaign
from .enrichment.runner import Options


def build_parser():
    """
    Define la interfaz de ejecución.
    """

    parser = argparse.ArgumentParser(
        description=(
            "Prospect Cleaner: procesamiento "
            "y generación de Leads por campaña."
        )
    )

    parser.add_argument(
        "--campaign",
        required=True,
        type=Path,
        help="Archivo JSON de configuración.",
    )

    parser.add_argument(
        "--allow-unmatched-outside-campaign",
        action="store_true",
        help=(
            "Permite continuar ante oportunidades "
            "sin coincidencia, cuando la exportación "
            "incluye cuentas externas a la campaña."
        ),
    )

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="Procesar sin conexiones externas.")
    mode.add_argument(
        "--online", action="store_true", help="Solicitar el plan y confirmar en terminal."
    )
    parser.add_argument(
        "--decisions", type=Path, help="Aplicar decisiones locales sin consultar Gemini."
    )
    return parser


def _confirm(summary):
    print(summary, file=sys.stderr)
    if not sys.stdin.isatty():
        return False
    print(
        "¿Desea realizar una búsqueda en línea? [S/N, predeterminado N]: ",
        file=sys.stderr,
        end="",
        flush=True,
    )
    try:
        return input().strip().casefold() in {"s", "sí", "si"}
    except (EOFError, KeyboardInterrupt):
        return False


def _explain_enrichment(summary):
    reasons = set(summary.get("errors", {}))
    reasons.add(summary.get("reason"))
    reasons.add(summary.get("review_error"))
    hints = {
        "DISABLED": "Módulo desactivado en los ajustes de la campaña.",
        "OPTIONAL_DEPENDENCIES_MISSING": "Solicite a TI la instalación de requirements-enrichment.txt.",
        "CHECK_IT_POLICY_MODEL_OR_OUTPUT": "Revise con TI la autorización, vigencia, modelo y permisos de la carpeta.",
        "IT_POLICY_CHANGED": "La política cambió durante la confirmación. Revise el plan de nuevo.",
        "MISSING_CREDENTIALS": "Falta la credencial empresarial. Solicite a TI su configuración segura.",
        "CHECK_CREDENTIALS": "Compruebe con TI el proyecto, la clave autorizada y sus permisos.",
        "INCOMPLETE_OPEN_OPPORTUNITY_COMPARISON": "Revise las oportunidades pendientes antes del enriquecimiento.",
        "CHECK_CONFIGURATION_OR_DECISIONS": "Revise los ajustes y la vigencia y formato de las decisiones.",
        "NO_USABLE_EVIDENCE": "Hay objetivos sin evidencia profesional autorizada y vigente.",
        "WRITE_FAILED": "No se pudo guardar el archivo de revisión. Compruebe permisos y espacio libre.",
        "RATE_LIMITED": "Se alcanzó la cuota del proveedor. Consulte los límites del proyecto.",
        "CANCELLED": "Se canceló el enriquecimiento. Se conservan los resultados locales.",
        "ENRICHMENT_FAILED": "No se completó el enriquecimiento. Se conserva la salida local.",
    }
    if "RATE_LIMITED" in summary.get("statuses", {}):
        reasons.add("RATE_LIMITED")
    for code, hint in hints.items():
        if code in reasons:
            print(hint, file=sys.stderr)
    if summary.get("obsolete_decisions"):
        print(
            "Se omitieron decisiones que ya no coinciden con la campaña o las fichas.",
            file=sys.stderr,
        )


def main(argv=None):

    parser = build_parser()

    args = parser.parse_args(argv)
    if args.online and args.decisions:
        parser.error("--decisions es exclusivamente local.")

    try:

        campaign = load_campaign_config(
            args.campaign
        )

        execution = load_campaign_execution_config(
            args.campaign
        )

        policy = load_job_title_policy(
            execution.job_title_policy_path
        )

        output_config = LeadOutputConfig(
            **execution.output_fields
        )

        postal_regions = load_postal_regions(
            execution.postal_regions_path
        )

        enrichment = None
        section = execution.online_enrichment
        enabled = isinstance(section, dict) and section.get("enabled") is True
        if args.decisions or (not args.offline and (args.online or enabled)):
            enrichment = Options(section, _confirm, args.decisions)

        result = process_campaign(
            enrichment=enrichment,
            config=campaign,

            job_title_policy=policy,

            output_config=output_config,

            postal_regions=postal_regions,

            max_contacts_per_account=(
                execution.max_contacts_per_account
            ),

            allow_unmatched_outside_campaign=(
                args.allow_unmatched_outside_campaign
            ),
        )

        summary = {
            "campaign_id": campaign.campaign_id,

            "output_path": str(
                result.output_path
            ),

            "report_path": str(
                result.report_path
            ),

            "comparison_complete": (
                result.comparison_complete
            ),

            "eligible_comparison_complete": (
                result.eligible_comparison_complete
            ),

            "accounts": result.report["accounts"],

            "opportunities": (
                result.report["opportunities"]
            ),

            "geography": (
                result.report["geography"]
            ),

            "leads": result.report["leads"],
        }

        if "enrichment" in result.report:
            summary["enrichment"] = result.report["enrichment"]
            _explain_enrichment(summary["enrichment"])

        print(
            json.dumps(
                summary,
                ensure_ascii=False,
                indent=2,
            )
        )

        return 0

    except (OSError, ValueError) as error:

        print(
            f"ERROR: {error}",
            file=sys.stderr,
        )

        return 1


if __name__ == "__main__":
    raise SystemExit(main())