from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

import pandas as pd

from .config import CleaningConfig
from .normalize import is_blank


# Implementación anterior, mantenida hasta migrar el pipeline.

def txt(value):
    if value is None or pd.isna(value):
        return ""

    return str(value).strip()


def exclude_open_accounts(
    accounts,
    open_opportunities,
    account_id_column,
    opportunity_account_id_column,
    fuzzy_review=True,
    threshold=0.88,
):
    open_ids = set()

    if account_id_column and opportunity_account_id_column:
        open_ids = {
            txt(value)
            for value in open_opportunities[
                opportunity_account_id_column
            ]
            if txt(value)
        }

    open_keys = {
        txt(value)
        for value in open_opportunities["comparison_key"]
        if txt(value)
    }

    keys_by_initial = {}

    for key in sorted(open_keys):
        keys_by_initial.setdefault(key[:1], []).append(key)

    final = []
    excluded = []
    review = []
    exact = []

    for _, row in accounts.iterrows():

        account_id = (
            txt(row.get(account_id_column))
            if account_id_column
            else ""
        )

        key = txt(row.get("comparison_key"))

        reason = (
            "ID de cuenta"
            if account_id and account_id in open_ids
            else None
        )

        if not reason and key and key in open_keys:
            reason = "Clave de nombre normalizada"

        if reason:
            item = row.to_dict()
            item["match_reason"] = reason

            excluded.append(item)

            exact.append({
                "original_name": row.get("original_name", ""),
                "account_id": account_id,
                "match_reason": reason,
            })

            continue

        best_key, best_score = "", 0.0

        if fuzzy_review and len(key) >= 5:

            for candidate in keys_by_initial.get(key[:1], []):

                if min(len(key), len(candidate)) < 5:
                    continue

                score = SequenceMatcher(
                    None, key, candidate
                ).ratio()

                if score > best_score:
                    best_key = candidate
                    best_score = score

        if best_key and best_score >= threshold:

            item = row.to_dict()

            item["possible_open_account_key"] = best_key
            item["similarity"] = round(best_score, 3)
            item["review_reason"] = (
                "Coincidencia aproximada; no se excluyó automáticamente"
            )

            review.append(item)

        else:
            final.append(row.to_dict())

    return (
        pd.DataFrame(final),
        pd.DataFrame(excluded),
        pd.DataFrame(review),
        pd.DataFrame(exact),
    )


# Nueva implementación.

@dataclass
class AccountExclusionResult:
    accounts: pd.DataFrame
    opportunities: pd.DataFrame
    evidence: pd.DataFrame
    unresolved_opportunities: pd.DataFrame

    def _select(self, status):
        return self.accounts[
            self.accounts["processing_status"] == status
        ].copy()

    @property
    def eligible(self):
        return self._select("ELIGIBLE")

    @property
    def excluded(self):
        return self._select("EXCLUDED")

    @property
    def review(self):
        return self._select("MANUAL_REVIEW")

    @property
    def invalid(self):
        return self._select("INVALID")

    @property
    def duplicates(self):
        return self._select("DUPLICATE")

    @property
    def comparison_complete(self):
        return self.unresolved_opportunities.empty

    def comparison_complete_for_eligible(
            self,
            allow_unmatched=False,
        ):
            """
            Determina si las oportunidades pendientes
            representan un riesgo para las cuentas elegibles.
            """

            eligible_numbers = set(
                self.eligible["account_number_key"]
            )

            for row in self.unresolved_opportunities.to_dict(
                "records"
            ):

                identity_status = row["identity_status"]

                if identity_status == "MATCHED":
                    candidates = (
                        row["resolved_account_number"],
                    )
                else:
                    candidates = row[
                        "candidate_account_numbers"
                    ]

                # Las posibles coincidencias ya fueron
                # clasificadas para revisión individual.
                if candidates:

                    if any(
                        number in eligible_numbers
                        for number in candidates
                    ):
                        return False

                    continue

                # Una oportunidad externa sin candidatos
                # no bloquea las cuentas objetivo,
                # siempre que esta política esté autorizada.
                if (
                    allow_unmatched
                    and identity_status == "UNMATCHED"
                    and row.get("account_name_status") == "VALID"
                ):
                    continue

                # Identidad inválida o insuficiente.
                return False

            return True


def classify_opportunities(
    opportunities,
    all_are_open=True,
    config=None,
):
    config = config or CleaningConfig()

    result = opportunities.copy()

    if all_are_open:
        result["opportunity_status"] = "OPEN"
        return result

    if "stage" not in result.columns:
        raise ValueError(
            "Se necesita Stage para clasificar oportunidades"
        )

    def status_key(value):
        if is_blank(value):
            return ""

        return " ".join(str(value).casefold().split())

    open_values = {
        status_key(value)
        for value in config.open_status_values
    }

    closed_values = {
        status_key(value)
        for value in config.closed_status_values
    }

    if open_values.intersection(closed_values):
        raise ValueError(
            "Configuración de estados contradictoria"
        )

    def classify(value):
        key = status_key(value)

        if key in open_values:
            return "OPEN"

        if key in closed_values:
            return "CLOSED"

        return "UNKNOWN"

    result["opportunity_status"] = result["stage"].map(
        classify
    )

    return result


def exclude_resolved_open_accounts(
    accounts,
    opportunities,
    all_are_open=True,
    config=None,
):
    result = accounts.copy()

    opportunities = classify_opportunities(
        opportunities,
        all_are_open,
        config,
    )

    confirmed = set()
    possible = set()
    evidence = []

    known_numbers = set(
        result.loc[
            result["account_number_status"] == "VALID",
            "account_number_key",
        ]
    )

    for row in opportunities.to_dict("records"):

        opportunity_status = row["opportunity_status"]

        if opportunity_status == "CLOSED":
            continue

        identity_status = row["identity_status"]

        if identity_status == "MATCHED":
            candidates = (
                row["resolved_account_number"],
            )
        else:
            candidates = row["candidate_account_numbers"]

        confirmed_open = (
            opportunity_status == "OPEN"
            and identity_status == "MATCHED"
        )

        for number in candidates:

            if not number or number not in known_numbers:
                raise ValueError(
                    f"Identificador fuera de Accounts: {number!r}"
                )

            if confirmed_open:
                confirmed.add(number)
                evidence_type = "CONFIRMED_OPEN"

            else:
                possible.add(number)

                evidence_type = (
                    "UNKNOWN_STAGE"
                    if opportunity_status == "UNKNOWN"
                    else "POSSIBLE_OPEN"
                )

            record = row.copy()

            record["related_account_number"] = number
            record["evidence_type"] = evidence_type

            evidence.append(record)

    account_counts = Counter(
        row["account_number_key"]
        for row in result.to_dict("records")
        if row["account_number_key"]
        and row.get("cleaning_status") != "DUPLICATE"
    )

    statuses = []
    reasons = []

    for row in result.to_dict("records"):

        number = row["account_number_key"]
        cleaning_status = row.get("cleaning_status")

        if row["account_number_status"] != "VALID":
            status = "INVALID"
            reason = "INVALID_ACCOUNT_NUMBER"

        elif row["account_name_status"] != "VALID":
            status = "INVALID"
            reason = "INVALID_ACCOUNT_NAME"

        elif cleaning_status == "DUPLICATE":
            status = "DUPLICATE"
            reason = "EXACT_DUPLICATE_ACCOUNT"

        elif number in confirmed:
            status = "EXCLUDED"
            reason = "OPEN_OPPORTUNITY"

        elif number in possible:
            status = "MANUAL_REVIEW"
            reason = "POSSIBLE_OPEN_OPPORTUNITY"

        elif cleaning_status == "MANUAL_REVIEW":
            status = "MANUAL_REVIEW"
            reason = row["cleaning_reason"]

        elif account_counts[number] > 1:
            status = "MANUAL_REVIEW"
            reason = "DUPLICATE_ACCOUNT_NUMBER"

        else:
            status = "ELIGIBLE"
            reason = "NO_OPEN_OPPORTUNITY_FOUND"

        statuses.append(status)
        reasons.append(reason)

    result["processing_status"] = statuses
    result["processing_reason"] = reasons

    unresolved = opportunities[
        (
            opportunities["opportunity_status"] == "UNKNOWN"
        )
        | (
            (opportunities["opportunity_status"] == "OPEN")
            & (opportunities["identity_status"] != "MATCHED")
        )
    ].copy()

    evidence_columns = [
        *opportunities.columns,
        "related_account_number",
        "evidence_type",
    ]

    return AccountExclusionResult(
        accounts=result,
        opportunities=opportunities,
        evidence=pd.DataFrame(
            evidence,
            columns=evidence_columns,
        ),
        unresolved_opportunities=unresolved,
    )