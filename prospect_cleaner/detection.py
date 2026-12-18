
import re
from difflib import SequenceMatcher

from .normalize import clean_display_name


# Encabezados conocidos para cada tipo de dato.
# Estos alias sirven como pistas, no como nombres obligatorios.
ALIASES = {
    "account_name": [
        "account name", "account legal name", "company name",
        "company", "business name", "business", "organization",
        "organisation", "customer name", "customer", "client name",
        "client", "account", "nombre de empresa", "empresa",
        "nombre de cuenta", "cuenta", "nombre del cliente",
        "razon social", "razón social", "sp customer name", "sp costumer",
        "customer account name",
    ],
    "account_id": [
        "account id", "accountid", "account number", "account no",
        "account #", "customer id", "customer number", "customer no",
        "customer #", "customer code", "client id", "client number",
        "salesforce account id", "salesforce id", "sf account id",
        "sp customer number", "sp customer #",
        "id de cuenta", "id cuenta", "numero de cuenta",
        "número de cuenta", "numero de cliente", "número de cliente",
        "codigo de cliente", "código de cliente",
    ],
    "opportunity_account_name": [
        "account name", "company name", "company",
        "business name", "organization", "organisation",
        "customer name", "client name", "account",
        "nombre de empresa", "empresa", "nombre de cuenta",
        "nombre del cliente", "cuenta", "sp customer name",
        "customer account name",
    ],
    "opportunity_account_id": [
        "account id", "accountid", "account number", "account no",
        "account #", "customer id", "customer number", "customer no",
        "customer #", "customer code", "client id", "client number",
        "salesforce account id", "sf account id",
        "account number id", "account identifier",
        "id de cuenta", "id cuenta", "numero de cuenta",
        "número de cuenta", "numero de cliente", "número de cliente",
        "codigo de cliente", "código de cliente",
    ],
    "opportunity_status": [
        "opportunity status", "opportunity stage", "deal status",
        "deal stage", "sales stage", "status", "stage",
        "estado de oportunidad", "estado oportunidad",
        "etapa de oportunidad", "estado", "etapa",
    ],
}


def norm_header(value):
    """Normaliza encabezados de distintas fuentes para compararlos."""

    text = clean_display_name(value).casefold().strip()

    # Convierte encabezados de tablas como Table1[SP Customer Name]
    # en SP Customer Name.
    # Definimos la siguiente expresión regular
    match = re.fullmatch(r"[^\[]+\[(.*?)\]", text)
    if match:
        text = match.group(1)

    # Unifica símbolos y separadores habituales en encabezados.
    text = text.replace("#", " number ")
    text = re.sub(r"[_\-./\\]+", " ", text)
    text = re.sub(r"[()[\]{}:]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    return text



def header_score(header, aliases):
    """
    Puntúa la coincidencia entre un encabezado y los alias conocidos.

    Las coincidencias exactas tienen prioridad.
    Las coincidencias parciales y aproximadas requieren alias
    de al menos dos palabras para evitar falsos positivos.
    """

    normalized = norm_header(header)
    best = 0.0

    for alias in aliases:
        candidate = norm_header(alias)

        # Coincidencia exacta: máxima confianza.
        if normalized == candidate:
            return 1.0

        # Evitar coincidencias parciales con palabras genéricas
        # como "account", "customer" o "company".
        if len(candidate.split()) < 2:
            continue

        # Coincidencia de una frase dentro de un encabezado más largo.
        if candidate in normalized:
            best = max(best, 0.93)
            continue

        # Similitud aproximada para variaciones de escritura.
        similarity = SequenceMatcher(
            None, normalized, candidate
        ).ratio()

        if similarity >= 0.86:
            best = max(best, similarity * 0.90)

    return best



def content_score(series, role):
    """
    Calcula evidencia complementaria a partir de los valores.

    El contenido por sí solo no demuestra que una columna sea un
    nombre de cuenta o un identificador. Por eso esta puntuación
    no se usa para elegir automáticamente esas columnas.
    """

    values = series.dropna().astype(str).map(str.strip)
    values = values[values != ""].head(300)

    if values.empty:
        return 0.0

    if role in ("account_name", "opportunity_account_name"):
        text_ratio = sum(
            any(char.isalpha() for char in value)
            for value in values
        ) / len(values)

        return text_ratio

    if role in ("account_id", "opportunity_account_id"):
        id_ratio = sum(
            bool(re.fullmatch(r"[A-Za-z0-9_-]{2,40}", value.replace(" ", "")))
            for value in values
        ) / len(values)

        return id_ratio

    if role == "opportunity_status":
        known = {
            "open", "opened", "in progress", "active",
            "closed", "won", "lost", "closed won", "closed lost",
            "abierta", "abierto", "cerrada", "cerrado",
            "ganada", "ganado", "perdida", "perdido",
            "en curso", "en progreso",
        }

        return sum(
            norm_header(value) in known for value in values
        ) / len(values)

    return 0.0


def detect_column(df, role, override=None, minimum=0.55):
    """
    Detecta una columna por su encabezado.

    Si se proporciona override, utiliza esa columna explícitamente.
    Si la detección automática no tiene suficiente confianza o es
    ambigua, genera un error explicativo.
    """

    if role not in ALIASES:
        raise ValueError(f"Tipo de columna no reconocido: {role!r}")

    # Permite una selección explícita cuando sea necesaria.
    if override:
        if override not in df.columns:
            raise ValueError(
                f"Columna {override!r} no encontrada. "
                f"Columnas disponibles: {list(df.columns)}"
            )
        return override

    candidates = []

    for column in df.columns:
        if str(column).startswith("_"):
            continue

        score = header_score(column, ALIASES[role])

        if score >= minimum:
            candidates.append((column, round(score, 3)))

    candidates.sort(key=lambda item: item[1], reverse=True)

    if not candidates:
        raise ValueError(
            f"No se pudo identificar automáticamente la columna "
            f"{role!r}. Encabezados disponibles: {list(df.columns)}. "
            "Verifica que se haya leído la fila de encabezados correcta."
        )

    if (
        len(candidates) > 1
        and candidates[0][1] - candidates[1][1] < 0.08
    ):
        raise ValueError(
            f"Detección ambigua para {role!r}: {candidates[:5]}. "
            "Se necesita revisar los encabezados."
        )

    return candidates[0][0]


def detect_schema(accounts, opportunities, overrides, minimum):
    """
    Detecta las columnas necesarias en los archivos de cuentas y
    oportunidades. Los identificadores y estados son opcionales.
    """

    schema = {
        "account_name": detect_column(
            accounts, "account_name",
            overrides.account_name, minimum
        ),
        "opportunity_account_name": detect_column(
            opportunities, "opportunity_account_name",
            overrides.opportunity_account_name, minimum
        ),
    }

    optional_roles = [
        ("account_id", accounts, "account_id"),
        (
            "opportunity_account_id",
            opportunities,
            "opportunity_account_id",
        ),
        (
            "opportunity_status",
            opportunities,
            "opportunity_status",
        ),
    ]

    for role, dataframe, override_name in optional_roles:
        override = getattr(overrides, override_name)

        try:
            schema[role] = detect_column(
                dataframe, role, override, minimum
            )
        except ValueError:
            # Si el usuario especificó una columna, el error debe
            # mostrarse; no se debe ignorar una configuración inválida.
            if override:
                raise

            # Si no se encuentra un campo opcional, se registra
            # como ausente para que el resto del proceso lo gestione.
            schema[role] = None

    return schema

import pandas as pd

from .schemas import SOURCE_SCHEMAS


SOURCE_ALIASES = {
    "accounts": {
        "account_number": (
            "SP Costumen#",
            "SP Costumer#",
            "SP Customer#",
        ),
        "account_name": (
            "SP Costumer Name",
            "SP Customer Name",
        ),
        "postal_code": (
            "Código postal",
            "Zip/Postal Code",
        ),
    },
    "opportunities": {
        "stage": ("Opportunity Stage",),
        "contact_email": ("Contact: Email", "Email"),
        "opportunity_type": ("Type",),
    },
    "contacts": {
        "contact_name": ("Primary Contact",),
        "email": ("Contact: Email",),
        "phone": ("Contact: Direct Phone",),
        "job_title": ("Contact: Title",),
        "postal_code": ("Zip/Postal Code",),
        "segment": ("Frozen Market Current Year Segment L1",),
    },
    "active_leads": {
        "account_number": ("SAP Account Number",),
        "account_name": ("Company / Account",),
        "created_date": ("Create Date",),
        "job_title": ("Title",),
    },
}


def canonicalize_source(df, source_name, overrides=None):
    """Transforma una fuente a su esquema interno."""

    schema = SOURCE_SCHEMAS[source_name]
    aliases = SOURCE_ALIASES[source_name]
    overrides = overrides or {}

    unknown = set(overrides) - set(schema.columns)

    if unknown:
        raise ValueError(
            f"Campos internos desconocidos: {sorted(unknown)}"
        )

    metadata = [
        column for column in df.columns
        if column.startswith("_source_")
    ]

    source_columns = [
        column for column in df.columns
        if column not in metadata
    ]

    result = df[metadata].copy()
    mapping = {}
    used_columns = set()

    for field in schema.columns:
        override = overrides.get(field)

        if override is not None:
            if override not in source_columns:
                raise ValueError(
                    f"{source_name}: columna {override!r} no encontrada"
                )

            selected = override

        else:
            accepted = {
                norm_header(name)
                for name in (field, *aliases.get(field, ()))
            }

            candidates = [
                column for column in source_columns
                if norm_header(column) in accepted
            ]

            if len(candidates) > 1:
                raise ValueError(
                    f"{source_name}: campo ambiguo {field!r}: "
                    f"{candidates}"
                )

            selected = candidates[0] if candidates else None

        if selected is None:
            if field in schema.required:
                raise ValueError(
                    f"{source_name}: falta el campo obligatorio {field!r}"
                )

            result[field] = pd.NA
            mapping[field] = None
            continue

        if selected in used_columns:
            raise ValueError(
                f"Columna asignada más de una vez: {selected!r}"
            )

        used_columns.add(selected)

        result[field] = df[selected]
        mapping[field] = selected

    return result, mapping