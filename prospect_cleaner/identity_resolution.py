from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

import pandas as pd


@dataclass(frozen=True)
class IdentityMatch:
    status: str
    reason: str
    account_number: str = ""
    method: str = ""
    candidates: tuple[str, ...] = ()
    similarity: float | None = None


class AccountIdentityIndex:
    """Índice de cuentas construido a partir de Accounts."""

    def __init__(
        self,
        accounts: pd.DataFrame,
        fuzzy_review: bool = True,
        threshold: float = 0.88,
    ):
        if not 0 <= threshold <= 1:
            raise ValueError("Umbral de similitud inválido")

        self.fuzzy_review = fuzzy_review
        self.threshold = threshold

        self.exact = defaultdict(set)
        self.review = defaultdict(set)
        self.invalid_exact = set()
        self.invalid_review = set()

        names_by_number = defaultdict(set)

        for row in accounts.to_dict("records"):

            if row["account_name_status"] != "VALID":
                continue

            name = row["account_name_key"]
            review_name = row["account_name_review_key"]

            if row["account_number_status"] != "VALID":
                self.invalid_exact.add(name)
                self.invalid_review.add(review_name)
                continue

            number = row["account_number_key"]

            self.exact[name].add(number)
            self.review[review_name].add(number)

            names_by_number[number].add(name)

        self.conflicting_numbers = {
            number
            for number, names in names_by_number.items()
            if len(names) > 1
        }

        self._cache = {}

    def resolve(self, name, review_name):
        cache_key = (name, review_name)

        if cache_key not in self._cache:
            self._cache[cache_key] = self._resolve(
                name,
                review_name,
            )

        return self._cache[cache_key]

    def _resolve(self, name, review_name):

        if not name:
            return IdentityMatch(
                status="INVALID_NAME",
                reason="Nombre ausente o inválido",
            )

        exact = tuple(sorted(self.exact.get(name, ())))

        if name in self.invalid_exact:
            return IdentityMatch(
                status="MANUAL_REVIEW",
                reason="Existe una cuenta con identificador inválido",
                candidates=exact,
            )

        if len(exact) > 1:
            return IdentityMatch(
                status="AMBIGUOUS",
                reason="Nombre asociado a varios números SAP",
                candidates=exact,
            )

        if len(exact) == 1:
            number = exact[0]

            if number in self.conflicting_numbers:
                return IdentityMatch(
                    status="AMBIGUOUS",
                    reason="Número SAP asociado a nombres diferentes",
                    candidates=exact,
                )

            return IdentityMatch(
                status="MATCHED",
                reason="Coincidencia exacta y única por nombre",
                method="EXACT_NAME",
                account_number=number,
                candidates=exact,
            )

        review = tuple(
            sorted(self.review.get(review_name, ()))
        )

        if review or review_name in self.invalid_review:
            return IdentityMatch(
                status="MANUAL_REVIEW",
                reason="Coincidencia por nombre de revisión",
                method="NORMALIZED_NAME",
                candidates=review,
            )

        if self.fuzzy_review and len(review_name) >= 5:
            candidates = set()
            best_score = 0.0
            found = False

            review_keys = (
                set(self.review) | self.invalid_review
            )

            for candidate in sorted(review_keys):

                if len(candidate) < 5:
                    continue

                matcher = SequenceMatcher(
                    None,
                    review_name,
                    candidate,
                    autojunk=False,
                )

                if matcher.quick_ratio() < self.threshold:
                    continue

                score = matcher.ratio()

                if score >= self.threshold:
                    found = True

                    candidates.update(
                        self.review.get(candidate, ())
                    )

                    best_score = max(best_score, score)

            if found:
                return IdentityMatch(
                    status="MANUAL_REVIEW",
                    reason="Posible coincidencia aproximada",
                    method="FUZZY_NAME",
                    candidates=tuple(sorted(candidates)),
                    similarity=round(best_score, 3),
                )

        return IdentityMatch(
            status="UNMATCHED",
            reason="No se encontró una cuenta correspondiente",
        )

def resolve_account_references(
    frame: pd.DataFrame,
    index: AccountIdentityIndex,
) -> pd.DataFrame:

    result = frame.copy()

    matches = [
        index.resolve(name, review_name)
        for name, review_name in zip(
            frame["account_name_key"],
            frame["account_name_review_key"],
        )
    ]

    result["identity_status"] = [
        match.status for match in matches
    ]

    result["identity_reason"] = [
        match.reason for match in matches
    ]

    result["identity_method"] = [
        match.method for match in matches
    ]

    result["resolved_account_number"] = [
        match.account_number for match in matches
    ]

    result["candidate_account_numbers"] = [
        match.candidates for match in matches
    ]

    result["identity_similarity"] = [
        match.similarity for match in matches
    ]

    return result

def resolve_contacts(
    contacts: pd.DataFrame,
    index: AccountIdentityIndex,
) -> pd.DataFrame:

    result = resolve_account_references(
        contacts,
        index,
    )

    numbers_by_id = defaultdict(set)

    for row in result.to_dict("records"):

        if (
            row["account_id_status"] == "VALID"
            and row["identity_status"] == "MATCHED"
        ):
            numbers_by_id[row["account_id_key"]].add(
                row["resolved_account_number"]
            )

    conflicts = {
        account_id: numbers
        for account_id, numbers in numbers_by_id.items()
        if len(numbers) > 1
    }

    for position, account_id in enumerate(
        result["account_id_key"]
    ):

        if account_id not in conflicts:
            continue

        updates = {
            "identity_status": "AMBIGUOUS",
            "identity_reason": (
                "Account ID asociado a varios números SAP"
            ),
            "identity_method": "CONFLICTING_ACCOUNT_ID",
            "resolved_account_number": "",
            "candidate_account_numbers": tuple(
                sorted(conflicts[account_id])
            ),
        }

        for column, value in updates.items():
            result.iat[
                position,
                result.columns.get_loc(column)
            ] = value

    return result