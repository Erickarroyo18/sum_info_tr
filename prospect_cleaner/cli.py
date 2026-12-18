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

    return parser


def main(argv=None):

    parser = build_parser()

    args = parser.parse_args(argv)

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

        result = process_campaign(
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