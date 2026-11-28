"""Event payload validation against the shared JSON Schema contracts.

The schema files in ``contracts/events`` are the single definition of each event's payload, shared
with any consumer. A producer validates its own payload before writing it to the outbox, exactly as
the Java `EventPublisher` did, so a renamed or missing field fails fast at the source. If the
contracts directory is absent (e.g. a minimal deployment), validation is skipped with one warning.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

log = logging.getLogger(__name__)

# contracts/events lives at the repository root: lendflow/core/events/schemas.py -> up 3.
_CONTRACTS_DIR = Path(__file__).resolve().parents[3] / "contracts" / "events"


@lru_cache(maxsize=1)
def _validators() -> dict[str, Any]:
    # Draft202012Validator is created dynamically by jsonschema, so it is annotated loosely here.
    result: dict[str, Any] = {}
    if not _CONTRACTS_DIR.is_dir():
        log.warning("event contracts dir %s not found; payload validation disabled", _CONTRACTS_DIR)
        return result
    for schema_file in _CONTRACTS_DIR.glob("*.schema.json"):
        event_type = schema_file.name.removesuffix(".schema.json")
        schema = json.loads(schema_file.read_text(encoding="utf-8"))
        result[event_type] = Draft202012Validator(schema)
    return result


def check(event_type: str, payload: dict[str, Any]) -> list[str]:
    """Return a list of problems; empty means the payload matches its contract (or has none)."""
    validator = _validators().get(event_type)
    if validator is None:
        return []
    return [error.message for error in validator.iter_errors(payload)]
