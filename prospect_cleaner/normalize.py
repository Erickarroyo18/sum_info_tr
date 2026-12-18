
import re
import unicodedata
import pandas as pd


def is_blank(value):
    """Comprueba si un valor está vacío, es nulo o contiene solo espacios."""
    return value is None or pd.isna(value) or str(value).strip() == ""


def clean_display_name(value):
    """
    Limpia el nombre de una empresa para su presentación,
    conservando su significado original.
    """
    if is_blank(value):
        return ""

    # Normaliza caracteres Unicode para unificar representaciones equivalentes.
    text = unicodedata.normalize("NFKC", str(value))

    # Elimina caracteres de formato invisibles.
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")

    # Reduce espacios repetidos y elimina espacios al inicio y al final.
    text = re.sub(r"\s+", " ", text).strip()

    # Elimina espacios innecesarios antes de signos de puntuación.
    text = re.sub(r"\s+([,.;:])", r"\1", text)

    return text


def _fold(text):
    """Convierte el texto a minúsculas y elimina las marcas de acentuación."""
    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def comparison_key(value, legal_suffixes=()):
    """
    Genera una clave normalizada para comparar nombres de empresas.

    Unifica diferencias de mayúsculas, acentos, símbolos y sufijos legales
    configurados, sin cortar automáticamente el nombre en la primera coma.
    """
    text = clean_display_name(value)

    # Devuelve una cadena vacía si el nombre no contiene información.
    if not text:
        return ""

    # Unifica mayúsculas, acentos y el símbolo '&'.
    text = _fold(text).replace("&", " and ")

    # Sustituye los signos de puntuación por espacios y normaliza los espacios.
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    # Normaliza los sufijos legales para compararlos con el mismo criterio.
    suffixes = []
    for suffix in legal_suffixes:
        suffix = _fold(str(suffix))
        suffix = re.sub(r"[^\w\s]", " ", suffix)
        suffix = re.sub(r"\s+", " ", suffix).strip()
        if suffix:
            suffixes.append(suffix)

    # Revisa primero los sufijos más largos y elimina como máximo
    # uno, únicamente cuando aparece al final del nombre.
    for suffix in sorted(suffixes, key=len, reverse=True):
        if text.endswith(" " + suffix) and text != suffix:
            text = text[:-(len(suffix) + 1)].strip()
            break

    return text

from numbers import Integral, Real
from math import isfinite

from .config import CleaningConfig


def normalize_account_number(value):
    """Normaliza identificadores SAP con prefijo 100."""

    if is_blank(value) or isinstance(value, bool):
        return ""

    if isinstance(value, Integral):
        text = str(int(value))

        if len(text) > 15:
            return ""

    elif isinstance(value, Real):
        if not isfinite(value) or value % 1 != 0:
            return ""

        text = str(int(value))

        if len(text) > 15:
            return ""

    else:
        text = str(value).strip()

    if not re.fullmatch(r"100[0-9]+", text):
        return ""

    return text


def normalize_account_id(value):
    """Normaliza identificadores Salesforce con prefijo 001."""

    if is_blank(value) or not isinstance(value, str):
        return ""

    text = value.strip()

    if not re.fullmatch(r"001[A-Za-z0-9]+", text):
        return ""

    return text


def normalize_account_name(value):
    """Genera una clave conservadora para relacionar empresas."""

    text = clean_display_name(value)

    if not any(char.isalnum() for char in text):
        return ""

    return text.casefold()


def normalize_email(value):
    """Normaliza el correo y comprueba su formato básico."""

    if is_blank(value):
        return ""

    text = str(value).strip().lower()

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", text):
        return ""

    return text


def normalization_status(original, normalized):
    if is_blank(original):
        return "MISSING"

    if not normalized:
        return "INVALID"

    return "VALID"


def normalize_source(df, config=None):
    """Añade claves normalizadas sin modificar los datos originales."""

    config = config or CleaningConfig()

    result = df.copy()

    normalizers = {
        "account_number": normalize_account_number,
        "account_id": normalize_account_id,
        "account_name": normalize_account_name,
        "email": normalize_email,
        "contact_email": normalize_email,
        "phone": normalize_phone,
    }

    for column, normalizer in normalizers.items():

        if column not in result.columns:
            continue

        normalized = result[column].map(normalizer)

        if column == "account_name":
            invalid_names = {
                normalize_account_name(value)
                for value in config.invalid_name_values
            }

            normalized = normalized.map(
                lambda value: "" if value in invalid_names else value
            )

        result[f"{column}_key"] = normalized

        result[f"{column}_status"] = [
            normalization_status(original, clean)
            for original, clean in zip(
                result[column], normalized
            )
        ]

    if "account_name" in result.columns:
        result["account_name_review_key"] = (
            result["account_name"].map(
                lambda value: comparison_key(
                    value,
                    config.legal_suffixes,
                )
            )
        )

    return result

def normalize_phone(value):
    """Normaliza teléfonos sin inferir códigos de país."""

    if is_blank(value) or isinstance(value, bool):
        return ""

    if isinstance(value, Integral):
        text = str(int(value))

    elif isinstance(value, Real):
        if not isfinite(value) or value % 1 != 0:
            return ""

        text = str(int(value))

    else:
        text = str(value).strip()

    text = re.sub(r"[\s().-]", "", text)

    if not re.fullmatch(r"\+?[0-9]{7,15}", text):
        return ""

    return text