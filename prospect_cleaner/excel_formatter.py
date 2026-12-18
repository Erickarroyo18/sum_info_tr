import json
import os
import tempfile
from pathlib import Path

import pandas as pd

from openpyxl import Workbook
from openpyxl.styles import (
    Alignment,
    Font,
    PatternFill,
)
from openpyxl.utils import get_column_letter

from .schemas import LEADS_COLUMNS
from .lead_generation import LeadGenerationResult


HEADER_FILL = PatternFill(
    fill_type="solid",
    fgColor="1F4E78",
)

HEADER_FONT = Font(
    bold=True,
    color="FFFFFF",
)

REVIEW_FILL = PatternFill(
    fill_type="solid",
    fgColor="FFFF00",
)

ENRICHMENT_FILL = PatternFill(
    fill_type="solid",
    fgColor="E7E6E6",
)

TEXT_COLUMNS = {
    "FirstName",
    "LastName",
    "Email",
    "Account number",
    "Account Name",
    "Title",
    "Phone",
    "Country",
    "City",
    "Zip/Postal Code",
}

VALID_EXPORT_STATUSES = {
    "READY",
    "REVIEW_ACTIVE_LEAD",
    "REVIEW_OUTPUT_DATA",
    "NEEDS_ENRICHMENT",
}

RESERVED_SHEETS = {
    "leads",
    "leads_ready",
    "auditoria_leads",
}


def _excel_value(value):
    """
    Convierte valores internos a tipos compatibles
    con Excel sin perder información de auditoría.
    """

    if isinstance(value, (tuple, list, dict)):
        return json.dumps(
            value,
            ensure_ascii=False,
            default=str,
        )

    if isinstance(value, set):
        return json.dumps(
            sorted(value, key=str),
            ensure_ascii=False,
            default=str,
        )

    if value is None or pd.isna(value):
        return None

    if isinstance(value, pd.Timestamp):
        if value.tzinfo is not None:
            return value.isoformat()

        return value.to_pydatetime()

    if hasattr(value, "item"):
        return value.item()

    return value


def _write_cell(cell, value, force_text=False):
    """
    Escribe valores sin interpretar texto externo
    como fórmulas de Excel.
    """

    value = _excel_value(value)

    if force_text:
        cell.number_format = "@"

        if value is not None:
            value = str(value)

    if isinstance(value, str):
        if len(value) > 32767:
            raise ValueError(
                f"Texto demasiado largo para Excel: "
                f"{cell.coordinate}"
            )

        cell.value = value
        cell.data_type = "s"

    else:
        cell.value = value


def _validate_generation(generation):
    """
    Verifica la correspondencia entre los Leads
    generados y su auditoría.
    """

    leads = generation.leads
    audit = generation.audit

    if list(leads.columns) != list(LEADS_COLUMNS):
        raise ValueError(
            "Las columnas de LEADS no coinciden "
            "con el esquema establecido."
        )

    required_audit_columns = {
        "excel_row",
        "export_status",
    }

    missing = required_audit_columns - set(
        audit.columns
    )

    if missing:
        raise ValueError(
            f"Columnas de auditoría faltantes: "
            f"{sorted(missing)}"
        )

    if len(leads) != len(audit):
        raise ValueError(
            "LEADS y su auditoría tienen "
            "diferente número de registros."
        )

    expected_rows = list(
        range(2, len(leads) + 2)
    )

    if (
        audit["excel_row"].isna().any()
        or audit["excel_row"].tolist() != expected_rows
    ):
        raise ValueError(
            "Las filas de auditoría no corresponden "
            "con las filas del Excel."
        )

    if not audit["export_status"].isin(
        VALID_EXPORT_STATUSES
    ).all():
        raise ValueError(
            "La auditoría contiene estados "
            "de exportación desconocidos."
        )


def _write_dataframe(
    worksheet,
    dataframe,
    text_columns=(),
):
    """
    Escribe un DataFrame aplicando formato uniforme.
    """

    if dataframe.columns.has_duplicates:
        raise ValueError(
            f"Columnas duplicadas en {worksheet.title}"
        )

    if len(dataframe) + 1 > 1048576:
        raise ValueError(
            f"Demasiadas filas en {worksheet.title}"
        )

    if len(dataframe.columns) > 16384:
        raise ValueError(
            f"Demasiadas columnas en {worksheet.title}"
        )

    columns = list(dataframe.columns)
    text_columns = set(text_columns)

    widths = [len(str(name)) for name in columns]

    # Encabezados.
    for column_index, name in enumerate(
        columns,
        start=1,
    ):
        cell = worksheet.cell(
            row=1,
            column=column_index,
        )

        _write_cell(cell, str(name))

        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(
            vertical="center",
        )

    # Registros.
    for row_index, values in enumerate(
        dataframe.itertuples(
            index=False,
            name=None,
        ),
        start=2,
    ):
        for column_index, value in enumerate(
            values,
            start=1,
        ):
            cell = worksheet.cell(
                row=row_index,
                column=column_index,
            )

            column_name = columns[column_index - 1]

            _write_cell(
                cell,
                value,
                force_text=column_name in text_columns,
            )

            if cell.value is not None:
                widths[column_index - 1] = max(
                    widths[column_index - 1],
                    len(str(cell.value)),
                )

    # Formato de visualización.
    worksheet.freeze_panes = "A2"
    worksheet.row_dimensions[1].height = 25

    if columns:
        worksheet.auto_filter.ref = (
            worksheet.dimensions
        )

    for index, width in enumerate(
        widths,
        start=1,
    ):
        worksheet.column_dimensions[
            get_column_letter(index)
        ].width = min(max(width + 3, 12), 50)


def _format_lead_statuses(worksheet, audit):
    """
    Colorea registros según su estado de exportación.
    """

    for row in audit.itertuples(index=False):

        if row.export_status in {
            "REVIEW_ACTIVE_LEAD",
            "REVIEW_OUTPUT_DATA",
        }:
            fill = REVIEW_FILL

        elif row.export_status == "NEEDS_ENRICHMENT":
            fill = ENRICHMENT_FILL

        else:
            continue

        for cell in worksheet[int(row.excel_row)]:
            cell.fill = fill


def _validate_extra_sheets(extra_sheets):

    used_names = set(RESERVED_SHEETS)

    for name, frame in extra_sheets.items():

        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 31
            or any(ch in name for ch in r'[]:*?/\ ')
        ):
            # Excel permite espacios normales.
            if (
                not isinstance(name, str)
                or not name.strip()
                or len(name) > 31
                or any(ch in name for ch in '[]:*?/\\')
            ):
                raise ValueError(
                    f"Nombre de hoja inválido: {name!r}"
                )

        normalized = name.casefold()

        if normalized in used_names:
            raise ValueError(
                f"Nombre de hoja duplicado: {name}"
            )

        if not isinstance(frame, pd.DataFrame):
            raise TypeError(
                f"La hoja {name} no es un DataFrame."
            )

        used_names.add(normalized)


def write_lead_workbook(
    output_path,
    generation: LeadGenerationResult,
    extra_sheets=None,
):
    """
    Genera el Excel final con los Leads,
    registros aprobados y hojas de auditoría.

    La escritura es atómica: solo reemplaza el archivo
    de destino si el nuevo Excel se guardó correctamente.
    """

    output = Path(output_path)

    if output.suffix.lower() != ".xlsx":
        raise ValueError(
            "El archivo de salida debe ser .xlsx"
        )

    extra_sheets = extra_sheets or {}

    _validate_generation(generation)
    _validate_extra_sheets(extra_sheets)

    output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    workbook = Workbook()

    temporary_path = None

    try:
        # Hoja principal.
        leads_sheet = workbook.active
        leads_sheet.title = "LEADS"

        _write_dataframe(
            leads_sheet,
            generation.leads,
            TEXT_COLUMNS,
        )

        _format_lead_statuses(
            leads_sheet,
            generation.audit,
        )

        # Registros aprobados exclusivamente.
        ready_sheet = workbook.create_sheet(
            "LEADS_READY"
        )

        ready_positions = [
            position
            for position, status in enumerate(
                generation.audit["export_status"]
            )
            if status == "READY"
        ]

        ready = generation.leads.iloc[
            ready_positions
        ]

        _write_dataframe(
            ready_sheet,
            ready,
            TEXT_COLUMNS,
        )

        # Auditoría.
        audit_sheet = workbook.create_sheet(
            "Auditoria_LEADS"
        )

        _write_dataframe(
            audit_sheet,
            generation.audit,
        )

        # Hojas adicionales del pipeline.
        for name, dataframe in extra_sheets.items():

            worksheet = workbook.create_sheet(name)

            _write_dataframe(
                worksheet,
                dataframe,
            )

        # Guardar primero en un archivo temporal.
        with tempfile.NamedTemporaryFile(
            dir=output.parent,
            suffix=".xlsx",
            delete=False,
        ) as temporary:

            temporary_path = Path(temporary.name)

        workbook.save(temporary_path)

        os.replace(
            temporary_path,
            output,
        )

    finally:
        workbook.close()

        if (
            temporary_path is not None
            and temporary_path.exists()
        ):
            temporary_path.unlink()

    return output