"""Exportación local de esquemas versionados, sin instanciar clientes."""

import json
from pathlib import Path

from .config import Policy, Preferences
from .contracts import Decisions, EnrichmentRequest, EnrichmentResult, Extraction


def schemas():
    for model in (EnrichmentRequest, EnrichmentResult, Extraction, Decisions, Preferences, Policy):
        name = f"{model.__name__}-1.0.schema.json"
        yield (
            name,
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$id": f"urn:prospect-cleaner:{model.__name__}:1.0",
                **model.model_json_schema(),
            },
        )


if __name__ == "__main__":
    dest = Path(__file__).resolve().parents[2] / "docs" / "schemas"
    dest.mkdir(exist_ok=True, parents=True)
    for name, schema in schemas():
        (dest / name).write_text(
            json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
