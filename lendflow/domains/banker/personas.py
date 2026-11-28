"""The test personas (design section 9.1), read from ``data/personas.json``.

The simulated eKYC recognises a persona from a token in the uploaded file name, so every result is
known in advance and no real document is ever needed. Ported from the Java ``Personas``. The data
file is the same ``test-data/personas.json`` shared across the repositories.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

_DATA_FILE = Path(__file__).resolve().parent / "data" / "personas.json"


@dataclass(frozen=True, slots=True)
class Persona:
    key: str
    face_score: int
    aml_result: str
    credit_score: int
    overdue_history: bool
    note: str
    appraisal: dict[str, Any] | None
    ocr: dict[str, str]


@lru_cache(maxsize=1)
def _by_key() -> dict[str, Persona]:
    data = json.loads(_DATA_FILE.read_text(encoding="utf-8"))
    loaded: dict[str, Persona] = {}
    for entry in data["personas"]:
        loaded[entry["key"]] = Persona(
            key=entry["key"],
            face_score=entry["faceScore"],
            aml_result=entry["amlResult"],
            credit_score=entry["creditScore"],
            overdue_history=entry["overdueHistory"],
            note=entry.get("note", ""),
            appraisal=entry.get("appraisal"),
            ocr=entry["ocr"],
        )
    return loaded


def all_personas() -> list[Persona]:
    return list(_by_key().values())


def by_key(key: str | None) -> Persona | None:
    return _by_key().get(key) if key else None


def from_file_name(file_name: str | None) -> Persona | None:
    """``"binh-id-front.png"`` -> ``"binh"``; an unknown name reads as an unreadable photo."""
    if not file_name:
        return None
    tokens = {t for t in re.split(r"[^a-z]+", file_name.lower()) if t}
    for persona in _by_key().values():
        if persona.key in tokens:
            return persona
    return None
