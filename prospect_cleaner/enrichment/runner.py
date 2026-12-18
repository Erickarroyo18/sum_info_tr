"""Frontera sin dependencias opcionales para el pipeline determinista."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Options:
    preferences: dict | None
    confirm: Callable[[str], bool]
    decisions: Path | None = None


def run_optional(options, config, contacts, baseline, titles, limit, evaluate, identity_index):
    try:
        from .integration import integrate

        return integrate(
            options, config, contacts, baseline, titles, limit, evaluate, identity_index
        )
    except ImportError:
        reason = "OPTIONAL_DEPENDENCIES_MISSING"
    except (KeyboardInterrupt, EOFError):
        reason = "CANCELLED"
    except PermissionError:
        reason = "CHECK_IT_POLICY_MODEL_OR_OUTPUT"
    except (OSError, ValueError, KeyError, TypeError):
        reason = "CHECK_CONFIGURATION_OR_DECISIONS"
    except Exception:
        # No volcar excepciones externas, fichas o credenciales.
        reason = "ENRICHMENT_FAILED"
    return baseline, {"status": "SKIPPED", "reason": reason}, {}, None
