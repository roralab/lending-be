"""The simulated OCR, face match and AML lookup B offers to A (design section 6.2).

The result depends only on the test data, never on the picture itself. Ported from the Java
``EkycSimulator``. The ``ekyc-timeout`` fault, which in the original made B answer past A's
3-second timeout, is modelled here by raising ``BankerUnavailable`` at once.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from lendflow.core.faults import FaultKeys, faults
from lendflow.domains.banker import BankerUnavailable, personas

log = logging.getLogger(__name__)

# Score returned when the selfie belongs to nobody, or to another persona.
_STRANGER_SCORE = 30


@dataclass(frozen=True, slots=True)
class OcrResult:
    readable: bool
    ocr: dict[str, str] | None
    persona: str | None
    aml_result: str | None


def _check_available() -> None:
    if faults.enabled(FaultKeys.EKYC_TIMEOUT):
        raise BankerUnavailable("ekyc-timeout fault: the simulated banker did not answer in time")


def read_id_card(front_file_name: str | None, customer_id: str) -> OcrResult:
    _check_available()
    persona = personas.from_file_name(front_file_name)
    if persona is None:
        log.info("ocr unreadable customerId=%s file=%s", customer_id, front_file_name)
        return OcrResult(readable=False, ocr=None, persona=None, aml_result=None)
    return OcrResult(
        readable=True, ocr=dict(persona.ocr), persona=persona.key, aml_result=persona.aml_result
    )


def match_face(selfie_file_name: str | None, id_persona_key: str | None, customer_id: str) -> int:
    _check_available()
    selfie = personas.from_file_name(selfie_file_name)
    id_card = personas.by_key(id_persona_key)
    if selfie is None:
        score = _STRANGER_SCORE
    elif id_card is not None:
        score = selfie.face_score if selfie.key == id_card.key else _STRANGER_SCORE
    else:
        score = selfie.face_score
    log.info("face match customerId=%s score=%d", customer_id, score)
    return score
