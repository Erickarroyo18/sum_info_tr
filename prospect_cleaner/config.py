from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path
import csv
import json

from .schemas import SOURCE_SCHEMAS


@dataclass
class ColumnOverrides:
    account_name: Optional[str] = None
    account_id: Optional[str] = None
    opportunity_account_name: Optional[str] = None
    opportunity_account_id: Optional[str] = None
    opportunity_status: Optional[str] = None


@dataclass
class CleaningConfig:
    legal_suffixes: tuple[str, ...] = (
        "incorporated", "inc", "corporation", "corp",
        "limited", "ltd", "llc", "l.l.c", "plc",
        "llp", "gmbh", "sa de cv", "s.a. de c.v.",
        "s de rl de cv", "s. de r.l. de c.v."
    )

    invalid_name_values: tuple[str, ...] = (
        "n/a", "na", "none", "null", "unknown",
        "not available", "no name", "-", "--"
    )

    open_status_values: tuple[str, ...] = (
        "open", "opened", "in progress", "active",
        "open opportunity", "abierta", "abierto",
        "en curso", "en progreso"
    )

    closed_status_values: tuple[str, ...] = (
        "closed", "won", "lost", "closed won",
        "closed lost", "cerrada", "cerrado",
        "ganada", "ganado", "perdida", "perdido"
    )

    minimum_column_confidence: float = 0.55
    fuzzy_review_threshold: float = 0.88
    deduplicate_by_name_when_ids_differ: bool = False


@dataclass
class RunConfig:
    output_path: str = "output/prospect_cleaning_results.xlsx"

    account_sheet: Optional[str] = None
    opportunities_sheet: Optional[str] = None
    contacts_sheet: Optional[str] = None

    overrides: ColumnOverrides = field(
        default_factory=ColumnOverrides
    )

    cleaning: CleaningConfig = field(
        default_factory=CleaningConfig
    )

    fuzzy_review: bool = True
    opportunities_are_open_only: bool = True

@dataclass(frozen=True)
class SourceConfig:

    path: Path

    sheet: str | None = None

    header_row: int = 1

    columns: dict[str, str] = field(
        default_factory=dict
    )

    additional_sheets: tuple[str, ...] = ()

    def __post_init__(self):

        if self.path.suffix.lower() not in (
            ".xlsx",
            ".xlsm",
            ".csv",
        ):
            raise ValueError(
                f"Formato no soportado: {self.path}"
            )

        if (
            type(self.header_row) is not int
            or self.header_row < 1
        ):
            raise ValueError(
                "header_row debe ser un entero positivo"
            )

        if not isinstance(
            self.additional_sheets,
            (list, tuple),
        ):
            raise ValueError(
                "additional_sheets debe ser una lista "
                "de nombres de hojas"
            )

        additional = tuple(
            self.additional_sheets
        )

        for sheet in additional:

            if (
                not isinstance(sheet, str)
                or not sheet.strip()
            ):
                raise ValueError(
                    "Nombre de hoja adicional inválido"
                )

        object.__setattr__(
            self,
            "additional_sheets",
            additional,
        )

        if self.path.suffix.lower() == ".csv":

            if self.sheet or additional:
                raise ValueError(
                    "Los archivos CSV no tienen hojas"
                )

        else:

            if (
                not isinstance(self.sheet, str)
                or not self.sheet.strip()
            ):
                raise ValueError(
                    f"Debe especificarse una hoja "
                    f"para {self.path}"
                )

            sheet_names = [
                name.casefold()
                for name in self.all_sheets
            ]

            if len(sheet_names) != len(
                set(sheet_names)
            ):
                raise ValueError(
                    "Existen nombres de hojas duplicados"
                )

        if len(set(self.columns.values())) != len(
            self.columns
        ):
            raise ValueError(
                "Una columna fuente tiene varios "
                "campos asignados"
            )

    @property
    def skiprows(self) -> int:

        return self.header_row - 1

    @property
    def all_sheets(self):

        return (
            self.sheet,
            *self.additional_sheets,
        )

@dataclass(frozen=True)
class CampaignConfig:
    campaign_id: str
    sources: dict[str, SourceConfig]
    output_path: Path
    opportunities_are_open_only: bool

    def __post_init__(self):
        if not self.campaign_id.strip():
            raise ValueError("La campaña debe tener un identificador")

        expected = set(SOURCE_SCHEMAS)
        received = set(self.sources)

        missing = expected - received
        unexpected = received - expected

        if missing or unexpected:
            raise ValueError(
                f"Fuentes faltantes: {sorted(missing)}. "
                f"Fuentes desconocidas: {sorted(unexpected)}"
            )

        if self.output_path.suffix.lower() != ".xlsx":
            raise ValueError("La salida debe ser un archivo .xlsx")

        if type(self.opportunities_are_open_only) is not bool:
            raise ValueError(
                "opportunities_are_open_only debe ser booleano"
            )

        for name, source in self.sources.items():
            schema = SOURCE_SCHEMAS[name]

            unknown = set(source.columns) - set(schema.columns)

            if unknown:
                raise ValueError(
                    f"Campos internos desconocidos en {name}: "
                    f"{sorted(unknown)}"
                )

            if name != "active_leads" and source.additional_sheets:
                raise ValueError(
                    "Por ahora las hojas adicionales solo están "
                    "soportadas para active_leads"
                )

            if source.path.resolve() == self.output_path.resolve():
                raise ValueError(
                    "El archivo de salida no puede sobrescribir una entrada"
                )

    def get_source(self, name: str) -> SourceConfig:
        return self.sources[name]


def load_campaign_config(path: str | Path) -> CampaignConfig:
    """Carga y valida la configuración JSON de una campaña."""

    config_path = Path(path).resolve()

    with config_path.open(encoding="utf-8") as file:
        data = json.load(file)

    base = config_path.parent

    sources = {
        name: SourceConfig(
            path=(base / source["path"]).resolve(),
            sheet=source.get("sheet"),
            header_row=source.get("header_row", 1),
            columns=source.get("columns", {}),
            additional_sheets=source.get("additional_sheets", []),
        )
        for name, source in data["sources"].items()
    }

    return CampaignConfig(
        campaign_id=data["campaign_id"],
        sources=sources,
        output_path=(base / data["output_path"]).resolve(),
        opportunities_are_open_only=data["opportunities_are_open_only"],
    )

ALLOWED_OUTPUT_FIELDS = {
    "segment",
    "primary_campaign_source",
    "owner",
    "currency_iso_code",
    "source",
    "description",
}


@dataclass
class CampaignExecutionConfig:

    job_title_policy_path: Path

    postal_regions_path: Path | None

    max_contacts_per_account: int

    output_fields: dict[str, str]
    online_enrichment: dict | None = None


def load_campaign_execution_config(campaign_path):
    """
    Carga los parámetros comerciales asociados
    a una configuración de campaña.
    """

    campaign_path = Path(campaign_path).resolve()

    settings_path = campaign_path.with_suffix(
        ".settings.json"
    )

    with settings_path.open(
        encoding="utf-8"
    ) as file:

        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            "La configuración debe ser un objeto JSON."
        )

    allowed_keys = {
        "job_title_policy",
        "postal_regions",
        "max_contacts_per_account",
        "output_fields",
        "online_enrichment",
    }

    unknown_keys = set(data) - allowed_keys

    if unknown_keys:
        raise ValueError(
            f"Configuraciones desconocidas: "
            f"{sorted(unknown_keys)}"
        )

    base = settings_path.parent

    # Política de Job Titles.

    policy = data.get("job_title_policy")

    if not isinstance(policy, str) or not policy.strip():
        raise ValueError(
            "Se requiere una política de Job Titles."
        )

    policy_path = (base / policy).resolve()

    if not policy_path.is_file():
        raise FileNotFoundError(
            f"No existe la política: {policy_path}"
        )

    if policy_path.suffix.lower() != ".json":
        raise ValueError(
            "La política de Job Titles debe ser JSON."
        )

    # Catálogo geográfico opcional.

    postal = data.get("postal_regions")

    postal_path = None

    if postal is not None:

        if (
            not isinstance(postal, str)
            or not postal.strip()
        ):
            raise ValueError(
                "Ruta de catálogo postal inválida."
            )

        postal_path = (base / postal).resolve()

        if not postal_path.is_file():
            raise FileNotFoundError(
                f"No existe el catálogo: {postal_path}"
            )

        if postal_path.suffix.lower() != ".csv":
            raise ValueError(
                "El catálogo postal debe ser CSV."
            )

    # Límite comercial de contactos.

    limit = data.get(
        "max_contacts_per_account",
        3,
    )

    if type(limit) is not int or not 1 <= limit <= 3:
        raise ValueError(
            "El máximo debe estar entre 1 y 3."
        )

    # Valores configurables de LEADS.

    output_fields = data.get(
        "output_fields",
        {},
    )

    if not isinstance(output_fields, dict):
        raise ValueError(
            "output_fields debe ser un objeto JSON."
        )

    unknown_fields = (
        set(output_fields) - ALLOWED_OUTPUT_FIELDS
    )

    if unknown_fields:
        raise ValueError(
            f"Campos de salida desconocidos: "
            f"{sorted(unknown_fields)}"
        )

    for key, value in output_fields.items():

        if not isinstance(value, str):
            raise ValueError(
                f"El campo {key!r} debe ser texto."
            )

    return CampaignExecutionConfig(
        job_title_policy_path=policy_path,
        postal_regions_path=postal_path,
        max_contacts_per_account=limit,
        output_fields=output_fields,
        online_enrichment=data.get("online_enrichment"),
    )


def load_postal_regions(path):
    """
    Carga un catálogo de provincias mediante
    país y código postal exacto.

    No realiza inferencias geográficas.
    """

    if path is None:
        return {}

    path = Path(path)

    regions = {}

    required = {
        "country",
        "postal_code",
        "province",
    }

    with path.open(
        encoding="utf-8-sig",
        newline="",
    ) as file:

        reader = csv.DictReader(file)

        headers = reader.fieldnames or []

        if (
            set(headers) != required
            or len(headers) != len(required)
        ):
            raise ValueError(
                "El catálogo requiere las columnas "
                "country, postal_code y province."
            )

        for row in reader:

            if None in row:
                raise ValueError(
                    f"Fila postal inválida: "
                    f"{reader.line_num}"
                )

            country = (
                row["country"] or ""
            ).strip().casefold()

            postal_code = "".join(
                (row["postal_code"] or "").split()
            ).upper()

            province = (
                row["province"] or ""
            ).strip()

            if not all((
                country,
                postal_code,
                province,
            )):
                raise ValueError(
                    f"Datos postales incompletos "
                    f"en fila {reader.line_num}."
                )

            key = (
                country,
                postal_code,
            )

            if key in regions:
                raise ValueError(
                    f"Código postal duplicado: {key}"
                )

            regions[key] = province

    return regions