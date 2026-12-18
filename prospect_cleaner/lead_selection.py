from collections import defaultdict
from dataclasses import dataclass

import pandas as pd


@dataclass
class LeadSelectionResult:
    contacts: pd.DataFrame
    accounts_summary: pd.DataFrame

    def _select(self, status):

        return self.contacts[
            self.contacts["selection_status"] == status
        ].sort_values(
            ["resolved_account_number", "selection_rank"]
        ).copy()

    @property
    def selected(self):
        return self._select("SELECTED")

    @property
    def review(self):
        return self._select("REVIEW_ACTIVE_LEAD")

    @property
    def alternatives(self):
        return self._select("ALTERNATIVE")

    @property
    def accounts_without_contacts(self):

        return self.accounts_summary[
            (
                self.accounts_summary["selected_contacts"] == 0
            )
            & (
                self.accounts_summary["review_contacts"] == 0
            )
        ].copy()

    @property
    def accounts_requiring_enrichment(self):

        return self.accounts_summary[
            (
                self.accounts_summary["selected_contacts"] == 0
            )
            | (
                self.accounts_summary["review_contacts"] > 0
            )
        ].copy()


def _ranking_key(row, position):

    return (
        -int(row["job_title_status"] == "QUALIFIED"),
        -int(row["job_title_score"]),
        -int(row["contactability_priority"]),
        row.get("contact_name_key", ""),
        row.get("email_key", ""),
        row.get("phone_key", ""),
        position,
    )


def select_leads(
    accounts: pd.DataFrame,
    contacts: pd.DataFrame,
    max_contacts_per_account: int = 3,
) -> LeadSelectionResult:

    if (
        type(max_contacts_per_account) is not int
        or not 1 <= max_contacts_per_account <= 3
    ):
        raise ValueError(
            "El máximo de contactos debe estar entre 1 y 3"
        )

    eligible = accounts[
        accounts["processing_status"] == "ELIGIBLE"
    ].copy()

    if eligible["account_number_key"].duplicated().any():
        raise ValueError("Existen cuentas elegibles duplicadas")

    eligible_numbers = set(
        eligible["account_number_key"]
    )

    result = contacts.copy()

    records = result.to_dict("records")

    statuses = ["NOT_ELIGIBLE"] * len(result)
    reasons = ["CONTACT_NOT_ELIGIBLE"] * len(result)
    ranks = [None] * len(result)

    available = defaultdict(list)
    existing = defaultdict(list)

    seen_emails = set()
    seen_people = set()

    # Clasificar candidatos disponibles y Active Leads.

    for position, row in enumerate(records):

        validation = row["lead_validation_status"]

        if validation not in (
            "AVAILABLE",
            "ACTIVE_LEAD",
            "POSSIBLE_ACTIVE_LEAD",
        ):
            continue

        number = row["resolved_account_number"]
        name = row["contact_name_key"]
        email = row.get("email_key", "")
        phone = row.get("phone_key", "")

        if number not in eligible_numbers:
            raise ValueError(
                f"Candidato de cuenta no elegible: {number}"
            )

        if row["contact_status"] != "CANDIDATE":
            raise ValueError(
                "Se recibió un contacto que no es candidato"
            )

        if row["job_title_status"] not in (
            "QUALIFIED",
            "FALLBACK",
        ):
            raise ValueError(
                "Se recibió un contacto no calificado"
            )

        if not name or not (email or phone):
            raise ValueError(
                "Candidato sin nombre o canal de contacto"
            )

        person = (number, name)

        # Comprobar que la deduplicación previa se realizó.

        if (
            person in seen_people
            or (email and email in seen_emails)
        ):
            raise ValueError(
                "Existen candidatos duplicados"
            )

        seen_people.add(person)

        if email:
            seen_emails.add(email)

        if validation == "AVAILABLE":

            available[number].append(position)

            statuses[position] = "ALTERNATIVE"
            reasons[position] = "CONTACT_LIMIT_REACHED"

        else:

            existing[number].append(position)

            statuses[position] = "ACTIVE_LEAD_NOT_SELECTED"
            reasons[position] = "ACTIVE_LEAD_HAS_ALTERNATIVES"

    statistics = {}

    # Seleccionar hasta tres contactos por cuenta.

    for number in sorted(eligible_numbers):

        available_positions = sorted(
            available[number],
            key=lambda position: _ranking_key(
                records[position],
                position,
            ),
        )

        existing_positions = sorted(
            existing[number],
            key=lambda position: _ranking_key(
                records[position],
                position,
            ),
        )

        selected = available_positions[
            :max_contacts_per_account
        ]

        remaining = (
            max_contacts_per_account - len(selected)
        )

        review = existing_positions[:remaining]

        for rank, position in enumerate(
            selected,
            start=1,
        ):

            statuses[position] = "SELECTED"
            reasons[position] = "AVAILABLE_CONTACT_SELECTED"
            ranks[position] = rank

        for rank, position in enumerate(
            review,
            start=len(selected) + 1,
        ):

            statuses[position] = "REVIEW_ACTIVE_LEAD"
            reasons[position] = "INSUFFICIENT_ALTERNATIVES"
            ranks[position] = rank

        if selected and review:
            account_status = "PARTIAL_REVIEW"

        elif selected:
            account_status = "READY"

        elif review:
            account_status = "NEEDS_REVIEW"

        else:
            account_status = "NEEDS_ENRICHMENT"

        statistics[number] = {
            "available_contacts": len(available_positions),
            "active_lead_contacts": len(existing_positions),
            "selected_contacts": len(selected),
            "review_contacts": len(review),
            "account_selection_status": account_status,
        }

    # Consolidar las decisiones de selección.

    result["selection_status"] = statuses
    result["selection_reason"] = reasons

    result["selection_rank"] = pd.array(
        ranks,
        dtype="Int64",
    )

    # Crear el resumen de cada cuenta.

    summary = eligible.sort_values(
        "account_number_key"
    ).copy()

    fields = (
        "available_contacts",
        "active_lead_contacts",
        "selected_contacts",
        "review_contacts",
        "account_selection_status",
    )

    for field in fields:

        summary[field] = [
            statistics[number][field]
            for number in summary["account_number_key"]
        ]

    return LeadSelectionResult(
        contacts=result,
        accounts_summary=summary,
    )