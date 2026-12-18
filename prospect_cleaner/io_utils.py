import csv
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook


def _validate_headers(headers):
    columns = [
        str(value).strip() if value is not None else ""
        for value in headers
    ]

    if not columns or any(not column for column in columns):
        raise ValueError("Existen encabezados vacíos")

    normalized = [column.casefold() for column in columns]

    if len(normalized) != len(set(normalized)):
        raise ValueError("Existen encabezados duplicados")

    reserved = {
        "_source_file",
        "_source_sheet",
        "_source_row",
    }

    if reserved.intersection(normalized):
        raise ValueError("Existen encabezados reservados")

    return columns


def _read_excel(path, sheet_name, header_row):
    workbook = load_workbook(
        path,
        read_only=True,
        data_only=True,
    )

    try:
        selected = sheet_name or workbook.sheetnames[0]

        if selected not in workbook.sheetnames:
            raise ValueError(
                f"Hoja {selected!r} no encontrada en {path.name}. "
                f"Disponibles: {workbook.sheetnames}"
            )

        worksheet = workbook[selected]

        rows = worksheet.iter_rows(
            min_row=header_row,
            values_only=True,
        )

        headers = _validate_headers(next(rows, ()))
        records = list(rows)

        frame = pd.DataFrame(
            records,
            columns=headers,
            dtype=object,
        )

        frame["_source_row"] = range(
            header_row + 1,
            header_row + 1 + len(frame),
        )

        return frame, selected

    finally:
        workbook.close()


def _read_csv(path, header_row):
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            with path.open(
                encoding=encoding,
                newline="",
            ) as file:

                reader = csv.reader(file, strict=True)

                for _ in range(header_row - 1):
                    next(reader, None)

                headers = _validate_headers(
                    next(reader, ())
                )

                records = []
                source_rows = []

                while True:
                    source_row = reader.line_num + 1

                    try:
                        row = next(reader)
                    except StopIteration:
                        break

                    if not row:
                        row = [""] * len(headers)

                    if len(row) != len(headers):
                        raise ValueError(
                            f"{path.name}, fila {source_row}: "
                            "número incorrecto de columnas"
                        )

                    records.append(row)
                    source_rows.append(source_row)

                frame = pd.DataFrame(
                    records,
                    columns=headers,
                    dtype=object,
                )

                frame["_source_row"] = source_rows

                return frame, None

        except UnicodeDecodeError:
            if encoding == "cp1252":
                raise


def read_table(path, sheet_name=None, header=0, skiprows=None):
    path = Path(path)

    if not path.is_file():
        raise FileNotFoundError(
            f"No existe el archivo: {path}"
        )

    if path.name.startswith("~$"):
        raise ValueError("No se admiten archivos temporales")

    if type(header) is not int or header < 0:
        raise ValueError("header debe ser un entero no negativo")

    if skiprows is None:
        skiprows = 0

    if type(skiprows) is not int or skiprows < 0:
        raise ValueError("skiprows debe ser un entero no negativo")

    header_row = header + skiprows + 1

    extension = path.suffix.lower()

    if extension in (".xlsx", ".xlsm"):
        frame, selected_sheet = _read_excel(
            path,
            sheet_name,
            header_row,
        )

    elif extension == ".csv":
        frame, selected_sheet = _read_csv(
            path,
            header_row,
        )

    else:
        raise ValueError(
            f"Formato no soportado: {extension}"
        )

    frame.insert(0, "_source_file", path.name)
    frame.insert(1, "_source_sheet", selected_sheet)

    return frame

from dataclasses import dataclass, field

from .config import CampaignConfig
from .detection import canonicalize_source


@dataclass
class LoadedSource:
    raw: pd.DataFrame
    data: pd.DataFrame
    mapping: dict[str, str | None]
    sheet_details: list[dict] = field(default_factory=list)


def load_campaign_sources(
    config: CampaignConfig,
) -> dict[str, LoadedSource]:
    """
    Lee y valida cada hoja de la fuente lógica.

    Consolida las hojas adicionales de Active Leads sin eliminar filas
    ni perder los metadatos de archivo, hoja y fila de origen.
    """

    sources = {}

    for name, source in config.sources.items():
        raw_frames = []
        canonical_frames = []
        sheet_details = []
        primary_mapping = None

        for sheet in source.all_sheets:
            raw = read_table(
                path=source.path,
                sheet_name=sheet,
                header=0,
                skiprows=source.skiprows,
            )

            try:
                data, mapping = canonicalize_source(
                    raw,
                    name,
                    source.columns,
                )
            except ValueError as error:
                # Mantener el mensaje original en la fuente principal.
                if sheet == source.sheet:
                    raise

                raise ValueError(
                    f"{name}, hoja adicional {sheet!r}: {error}"
                ) from error

            if primary_mapping is None:
                primary_mapping = mapping

            raw_frames.append(raw)
            canonical_frames.append(data)

            sheet_details.append({
                "sheet": sheet,
                "rows": len(raw),
                "columns": mapping,
            })

        if len(raw_frames) == 1:
            combined_raw = raw_frames[0]
            combined_data = canonical_frames[0]
        else:
            combined_raw = pd.concat(
                raw_frames,
                ignore_index=True,
                sort=False,
            )
            combined_data = pd.concat(
                canonical_frames,
                ignore_index=True,
                sort=False,
            )

        sources[name] = LoadedSource(
            raw=combined_raw,
            data=combined_data,
            mapping=primary_mapping,
            sheet_details=sheet_details,
        )

    return sources