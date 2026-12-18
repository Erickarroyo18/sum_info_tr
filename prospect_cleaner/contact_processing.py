from collections import defaultdict
from dataclasses import dataclass

import pandas as pd

from .normalize import clean_display_name
from .config import CleaningConfig


CONTACT_FIELDS = (
    "contact_name",
    "email",
    "job_title",
    "phone",
    "country",
    "city",
    "postal_code",
    "segment",
)


@dataclass
class ContactProcessingResult:
    contacts: pd.DataFrame
    accounts_without_candidates: pd.DataFrame

    def _select(self, status):
        return self.contacts[
            self.contacts["contact_status"] == status
        ].copy()

    @property
    def candidates(self):
        return self._select("CANDIDATE")

    @property
    def duplicates(self):
        return self._select("DUPLICATE")

    @property
    def review(self):
        return self._select("MANUAL_REVIEW")

    @property
    def orphans(self):
        return self._select("ORPHAN")

    @property
    def needs_enrichment(self):
        return self._select("NEEDS_ENRICHMENT")

    @property
    def account_not_eligible(self):
        return self._select("ACCOUNT_NOT_ELIGIBLE")

    @property
    def excluded(self):
        return self._select("EXCLUDED")


def _field_key(value):
    """Genera una clave de comparación conservadora."""

    return clean_display_name(value).casefold()


def _contact_name_key(value, invalid_names):
    """Normaliza y valida el nombre de un contacto."""

    if not isinstance(value, str):
        return ""

    text = _field_key(value)

    if text in invalid_names:
        return ""

    if not any(character.isalpha() for character in text):
        return ""

    return text


def is_excluded_email(value):
    """Identifica correos internos de Thomson Reuters."""

    text = clean_display_name(value).casefold()

    _, separator, domain = text.rpartition("@")

    return bool(
        separator and domain == "thomsonreuters.com"
    )


def process_contacts(
    accounts: pd.DataFrame,
    contacts: pd.DataFrame,
) -> ContactProcessingResult:
    """
    Procesa contactos asociados a cuentas elegibles.

    Identifica duplicados, valida los canales de contacto,
    excluye correos internos y conserva la evidencia de
    cada decisión sin eliminar registros originales.
    """

    result = contacts.copy()

    # Identificar las cuentas elegibles.

    eligible = accounts[
        accounts["processing_status"] == "ELIGIBLE"
    ].copy()

    if eligible["account_number_key"].duplicated().any():
        raise ValueError(
            "Existen cuentas elegibles duplicadas"
        )

    eligible_accounts = {
        row["account_number_key"]: row
        for row in eligible.to_dict("records")
    }

    known_numbers = set(
        accounts["account_number_key"]
    ) - {""}

    # Normalizar nombres de contacto.

    invalid_names = {
        _field_key(value)
        for value in CleaningConfig().invalid_name_values
    }

    result["contact_name_key"] = result["contact_name"].map(
        lambda value: _contact_name_key(
            value,
            invalid_names,
        )
    )

    records = result.to_dict("records")

    # Estructuras de clasificación y auditoría.

    statuses = []
    reasons = []
    contactability = []

    group_sizes = [1] * len(result)
    duplicate_of = [None] * len(result)

    groups = defaultdict(list)
    accounts_by_email = defaultdict(set)
    email_anchors = defaultdict(set)
    groups_by_person = defaultdict(set)

    # Identificar correos asociados a teléfonos conocidos.

    for row in records:

        # Los correos internos no participan en la
        # resolución de identidades de contactos.

        if is_excluded_email(row.get("email")):
            continue

        if row["identity_status"] != "MATCHED":
            continue

        number = row["resolved_account_number"]
        email = row.get("email_key", "")
        phone = row.get("phone_key", "")
        name = row["contact_name_key"]

        if email:
            accounts_by_email[email].add(number)

        if email and phone and name:
            email_anchors[
                (number, name, phone)
            ].add(email)

    # Clasificar contactos y construir grupos.

    for position, row in enumerate(records):

        number = row["resolved_account_number"]
        email = row.get("email_key", "")
        phone = row.get("phone_key", "")
        name = row["contact_name_key"]

        # Determinar los canales de contacto disponibles.

        if email and phone:
            channel = "BOTH"

        elif phone:
            channel = "PHONE_ONLY"

        elif email:
            channel = "EMAIL_ONLY"

        else:
            channel = "NONE"

        contactability.append(channel)

        identity = row["identity_status"]

        # Aplicar reglas de exclusión y elegibilidad.

        if is_excluded_email(row.get("email")):

            status = "EXCLUDED"
            reason = "INTERNAL_EMAIL_DOMAIN"

        elif identity == "UNMATCHED":

            status = "ORPHAN"
            reason = "ACCOUNT_NOT_FOUND"

        elif identity != "MATCHED":

            status = "MANUAL_REVIEW"
            reason = "ACCOUNT_IDENTITY_UNRESOLVED"

        elif number not in known_numbers:

            raise ValueError(
                f"Cuenta desconocida: {number}"
            )

        elif number not in eligible_accounts:

            status = "ACCOUNT_NOT_ELIGIBLE"
            reason = "ACCOUNT_EXCLUDED_OR_UNDER_REVIEW"

        elif not email and not phone:

            status = "NEEDS_ENRICHMENT"
            reason = "NO_CONTACT_CHANNEL"

        else:

            status = "CANDIDATE"
            reason = "VALID_CONTACT"

            if not name:

                status = "NEEDS_ENRICHMENT"
                reason = "MISSING_OR_INVALID_CONTACT_NAME"

            group = None

            # El correo es la primera clave para
            # relacionar registros de una misma persona.

            if email:

                group = (
                    number,
                    "EMAIL",
                    email,
                )

            # Cuando falta el correo, utilizar cuenta,
            # nombre y teléfono conjuntamente.

            elif phone and name:

                anchors = email_anchors[
                    (number, name, phone)
                ]

                if len(anchors) == 1:

                    group = (
                        number,
                        "EMAIL",
                        next(iter(anchors)),
                    )

                elif len(anchors) > 1:

                    status = "MANUAL_REVIEW"
                    reason = "PHONE_LINKED_TO_MULTIPLE_EMAILS"

                else:

                    group = (
                        number,
                        "PHONE",
                        name,
                        phone,
                    )

            if group is not None:

                groups[group].append(position)

                if name:

                    groups_by_person[
                        (number, name)
                    ].add(group)

        statuses.append(status)
        reasons.append(reason)

    # Resolver posibles duplicados.

    for group, positions in groups.items():

        number = group[0]

        for position in positions:
            group_sizes[position] = len(positions)

        emails = {
            records[position].get("email_key", "")
            for position in positions
        } - {""}

        # Un mismo correo asociado a distintas cuentas
        # requiere revisión.

        if any(
            len(accounts_by_email[email]) > 1
            for email in emails
        ):

            for position in positions:

                statuses[position] = "MANUAL_REVIEW"
                reasons[position] = (
                    "EMAIL_SHARED_ACROSS_ACCOUNTS"
                )

            continue

        # Detectar varias identidades para una misma
        # combinación de cuenta y nombre de persona.

        if any(
            len(
                groups_by_person[
                    (
                        number,
                        records[position]["contact_name_key"],
                    )
                ]
            ) > 1
            for position in positions
        ):

            for position in positions:

                statuses[position] = "MANUAL_REVIEW"
                reasons[position] = (
                    "MULTIPLE_CONTACT_IDENTITIES"
                )

            continue

        # Identificar información contradictoria.

        conflict_fields = []

        normalized_fields = {
            "contact_name": "contact_name_key",
            "phone": "phone_key",
            "email": "email_key",
        }

        for field in CONTACT_FIELDS:

            if field in normalized_fields:

                column = normalized_fields[field]

                keys = {
                    records[position].get(column, "")
                    for position in positions
                }

            else:

                keys = {
                    _field_key(
                        records[position].get(field)
                    )
                    for position in positions
                }

            keys.discard("")

            if len(keys) > 1:
                conflict_fields.append(field)

        if conflict_fields:

            for position in positions:

                statuses[position] = "MANUAL_REVIEW"

                reasons[position] = (
                    "CONFLICTING_CONTACT_DATA: "
                    + ", ".join(conflict_fields)
                )

            continue

        # Seleccionar únicamente registros válidos.

        candidates = [
            position
            for position in positions
            if statuses[position] == "CANDIDATE"
        ]

        if not candidates:
            continue

        # Priorizar ambos canales, después teléfono
        # y finalmente correo electrónico.

        priorities = {
            "BOTH": 3,
            "PHONE_ONLY": 2,
            "EMAIL_ONLY": 1,
            "NONE": 0,
        }

        def representative_key(position):

            row = records[position]

            field_values = tuple(
                clean_display_name(row.get(field))
                for field in CONTACT_FIELDS
            )

            completeness = sum(
                bool(value)
                for value in field_values
            )

            return (
                -priorities[contactability[position]],
                -completeness,
                field_values,
                clean_display_name(
                    row.get("opportunity_name")
                ),
                position,
            )

        representative = min(
            candidates,
            key=representative_key,
        )

        # Registrar los duplicados sin eliminarlos.

        for position in positions:

            if position == representative:
                continue

            statuses[position] = "DUPLICATE"
            reasons[position] = "REPEATED_CONTACT"

            duplicate_of[position] = records[
                representative
            ].get(
                "_source_row",
                representative + 1,
            )

    # Consolidar las decisiones de procesamiento.

    result["contact_status"] = statuses
    result["contact_reason"] = reasons
    result["contactability"] = contactability
    result["contact_group_size"] = group_sizes
    result["duplicate_of_source_row"] = duplicate_of

    # Recuperar los datos originales de Accounts
    # necesarios para generar posteriormente los Leads.

    for field in (
        "account_name",
        "postal_code",
        "account_owner",
    ):

        result[f"target_{field}"] = [
            eligible_accounts.get(
                number, {}
            ).get(field)
            for number in result["resolved_account_number"]
        ]

    # Identificar cuentas sin candidatos disponibles.

    accounts_with_candidates = set(
        result.loc[
            result["contact_status"] == "CANDIDATE",
            "resolved_account_number",
        ]
    )

    accounts_without_candidates = eligible[
        ~eligible["account_number_key"].isin(
            accounts_with_candidates
        )
    ].copy()

    return ContactProcessingResult(
        contacts=result,
        accounts_without_candidates=accounts_without_candidates,
    )