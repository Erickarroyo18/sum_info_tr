import pandas as pd
from .normalize import clean_display_name, comparison_key, is_blank


def clean_accounts(df, name_column, id_column, config):
    """
    Limpia y valida un DataFrame de cuentas, eliminando registros inválidos
    o duplicados según el nombre y el identificador de cuenta.

    Crea columnas auxiliares con el nombre original, el nombre normalizado
    y la clave de comparación. Registra en una auditoría la acción aplicada
    a cada registro y el motivo por el que se conserva o se elimina.

    Args:
        df (pd.DataFrame): DataFrame original con los datos de las cuentas.
        name_column (str): Nombre de la columna que contiene los nombres
            de las cuentas.
        id_column (str): Nombre de la columna que contiene los identificadores
            de las cuentas. Si no se proporciona, se utiliza el nombre para
            detectar duplicados.
        config: Configuración de limpieza que define los sufijos legales,
            los valores de nombres inválidos y las reglas de deduplicación.

    Returns:
        tuple[pd.DataFrame, pd.DataFrame]:
            - DataFrame con las cuentas válidas y conservadas.
            - DataFrame de auditoría con la acción y el motivo correspondiente
              a cada registro procesado.
    """
    # Crear una copia para conservar intacto el DataFrame de entrada.

    work = df.copy()
    work["original_name"] = work[name_column]
    work["normalized_name"] = work[name_column].map(clean_display_name)
    work["comparison_key"] = work[name_column].map(lambda x: comparison_key(x, config.legal_suffixes))
    invalid = {comparison_key(x, config.legal_suffixes) for x in config.invalid_name_values}
    audit, kept, seen_ids, seen_names = [], [], set(), set()

    for _, row in work.iterrows():
        name = row[name_column]
        key = row["comparison_key"]
        account_id = str(row.get(id_column, "")).strip() if id_column else ""
        if account_id.lower() in ("nan", "none"):
            account_id = ""
        reason = None
        if is_blank(name):
            reason = "Nombre vacío"
        elif key in invalid:
            reason = "Nombre incluido en la lista de valores inválidos"
        elif not any(ch.isalnum() for ch in str(name)):
            reason = "El nombre no contiene letras ni números"
        elif account_id and account_id in seen_ids:
            reason = f"ID de cuenta duplicado: {account_id}"
        elif not account_id and key in seen_names:
            reason = "Nombre duplicado según clave de comparación"
        elif account_id and config.deduplicate_by_name_when_ids_differ and key in seen_names:
            reason = "Nombre duplicado según clave de comparación"

        action = "removed" if reason else "kept"
        audit.append({"source_file": row.get("_source_file", ""), "source_row": row.get("_source_row", ""),
                      "original_name": name, "normalized_name": row["normalized_name"],
                      "action": action, "reason": reason or "Registro válido"})
        if reason:
            continue
        kept.append(row.to_dict())
        if account_id:
            seen_ids.add(account_id)
        seen_names.add(key)
    return pd.DataFrame(kept), pd.DataFrame(audit)

def prepare_opportunities(df, name_column, status_column, config, all_are_open=False):
    """
    Prepara los datos de oportunidades para compararlos con las cuentas.

    Normaliza los nombres y genera claves de comparación. Si no se especifica
    una columna de estado, considera todas las oportunidades como abiertas.
    De lo contrario, clasifica las oportunidades según las listas de estados
    abiertos y cerrados configuradas, e identifica los estados desconocidos
    que requieren revisión.

    Args:
        df (pd.DataFrame): DataFrame con los datos de las oportunidades.
        name_column (str): Nombre de la columna que contiene el nombre
            de la cuenta asociada a cada oportunidad.
        status_column (str | None): Nombre de la columna con el estado
            de la oportunidad. Si es None o está vacío, todas se consideran
            abiertas.
        config: Configuración que contiene los sufijos legales y los valores
            que identifican estados abiertos y cerrados.

    Returns:
        tuple[pd.DataFrame, pd.DataFrame]:
            - DataFrame con las oportunidades consideradas abiertas.
            - DataFrame con todas las oportunidades preparadas, incluyendo
              las columnas auxiliares de clasificación y revisión.
    """
    # Crear una copia para no modificar el DataFrame de entrada.

    work = df.copy()
    work["original_name"] = work[name_column]
    work["normalized_name"] = work[name_column].map(clean_display_name)
    work["comparison_key"] = work[name_column].map(lambda x: comparison_key(x, config.legal_suffixes))
    # Si el archivo ya contiene solo oportunidades abiertas, no volver a filtrar por Stage.
    if all_are_open:
        work["is_open"] = True
        work["status_review"] = False
        return work.copy(), work
    if not status_column:
        work["is_open"] = True
        work["status_review"] = False
        return work.copy(), work
    statuses = work[status_column].fillna("").astype(str).str.casefold().str.strip()
    statuses = statuses.map(lambda x: " ".join(x.split()))
    open_values = {" ".join(x.casefold().split()) for x in config.open_status_values}
    closed_values = {" ".join(x.casefold().split()) for x in config.closed_status_values}
    work["is_open"] = statuses.isin(open_values)
    work["status_review"] = ~statuses.isin(open_values | closed_values)
    return work[work["is_open"]].copy(), work

from collections import defaultdict

from .schemas import ACCOUNTS_SCHEMA


def _value_key(value):
    """Representación comparable de un valor original."""

    if is_blank(value):
        return None

    return type(value).__name__, repr(value)


def clean_normalized_accounts(df, raw=None):
    """
    Clasifica cuentas normalizadas sin eliminar registros.

    Si se proporciona raw, compara también las columnas
    originales que no forman parte del esquema interno.
    """

    result = df.copy()

    if raw is not None:
        if not raw.index.equals(df.index):
            raise ValueError(
                "Los datos originales y normalizados no están alineados"
            )

        comparison = raw[
            [
                column for column in raw.columns
                if not column.startswith("_source_")
            ]
        ]
    else:
        comparison = df[
            [
                column for column in ACCOUNTS_SCHEMA.columns
                if column in df.columns
            ]
        ]

    records = result.to_dict("records")

    values = [
        tuple(_value_key(value) for value in row)
        for row in comparison.itertuples(
            index=False,
            name=None,
        )
    ]

    statuses = ["READY"] * len(result)
    reasons = ["VALID_ACCOUNT"] * len(result)
    group_sizes = [1] * len(result)
    duplicate_of = [None] * len(result)

    groups = defaultdict(list)

    for position, row in enumerate(records):

        if row["account_number_status"] != "VALID":
            statuses[position] = "INVALID"
            reasons[position] = "INVALID_ACCOUNT_NUMBER"
            continue

        if row["account_name_status"] != "VALID":
            statuses[position] = "INVALID"
            reasons[position] = "INVALID_ACCOUNT_NAME"

        groups[row["account_number_key"]].append(position)

    for number, positions in groups.items():

        if len(positions) == 1:
            continue

        for position in positions:
            group_sizes[position] = len(positions)

        signatures = {
            values[position]
            for position in positions
        }

        if len(signatures) == 1:

            if any(
                statuses[position] == "INVALID"
                for position in positions
            ):
                continue

            representative = min(
                positions,
                key=lambda position: (
                    records[position].get("_source_row", position),
                    position,
                ),
            )

            for position in positions:

                if position == representative:
                    continue

                statuses[position] = "DUPLICATE"
                reasons[position] = "EXACT_DUPLICATE_ACCOUNT"

                duplicate_of[position] = records[
                    representative
                ].get("_source_row", representative + 1)

            continue

        conflicting = any(
            len({
                values[position][column]
                for position in positions
                if values[position][column] is not None
            }) > 1
            for column in range(len(comparison.columns))
        )

        reason = (
            "CONFLICTING_ACCOUNT_DATA"
            if conflicting
            else "COMPLEMENTARY_ACCOUNT_DATA"
        )

        for position in positions:

            if statuses[position] == "INVALID":
                continue

            statuses[position] = "MANUAL_REVIEW"
            reasons[position] = reason

    result["cleaning_status"] = statuses
    result["cleaning_reason"] = reasons
    result["duplicate_group_size"] = group_sizes
    result["duplicate_of_source_row"] = duplicate_of

    return result