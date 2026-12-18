import re

from .normalize import clean_display_name


CANADIAN_PROVINCES = {
    "A": "Newfoundland and Labrador",
    "B": "Nova Scotia",
    "C": "Prince Edward Island",
    "E": "New Brunswick",
    "G": "Quebec",
    "H": "Quebec",
    "J": "Quebec",
    "K": "Ontario",
    "L": "Ontario",
    "M": "Ontario",
    "N": "Ontario",
    "P": "Ontario",
    "R": "Manitoba",
    "S": "Saskatchewan",
    "T": "Alberta",
    "V": "British Columbia",
    "Y": "Yukon",
}


CANADIAN_POSTAL_PATTERN = re.compile(
    r"[ABCEGHJKLMNPRSTVXY]"
    r"[0-9]"
    r"[ABCEGHJKLMNPRSTVWXYZ]"
    r"[0-9]"
    r"[ABCEGHJKLMNPRSTVWXYZ]"
    r"[0-9]"
)


def postal_key(country, postal_code):
    """
    Normaliza país y código postal.
    """

    country = clean_display_name(
        country
    ).casefold()

    postal_code = "".join(
        clean_display_name(postal_code).split()
    ).upper()

    return country, postal_code


def canadian_province(country, postal_code):
    """
    Determina la provincia a partir de un código
    postal canadiense sintácticamente válido.

    No realiza consultas externas.
    """

    country, postal_code = postal_key(
        country,
        postal_code,
    )

    if country not in {
        "ca",
        "can",
        "canada",
    }:
        return ""

    if not CANADIAN_POSTAL_PATTERN.fullmatch(
        postal_code
    ):
        return ""

    return CANADIAN_PROVINCES.get(
        postal_code[0],
        "",
    )


def build_postal_regions(
    contacts,
    explicit_regions=None,
):
    """
    Construye el catálogo geográfico utilizado
    en la generación de Leads.

    Las configuraciones explícitas tienen prioridad
    sobre las reglas deterministas.
    """

    regions = {}

    for row in contacts.to_dict("records"):

        country = row.get("country")

        postal_codes = (
            row.get("target_postal_code"),
            row.get("postal_code"),
        )

        for postal_code in postal_codes:

            province = canadian_province(
                country,
                postal_code,
            )

            if province:

                key = postal_key(
                    country,
                    postal_code,
                )

                regions[key] = province

    for key, province in (
        explicit_regions or {}
    ).items():

        country, postal_code = key

        regions[
            postal_key(country, postal_code)
        ] = province

    return regions