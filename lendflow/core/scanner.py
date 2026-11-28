"""A simulated malware scan.

In the same spirit as the simulated OCR and face match: a known answer a test can rely on, and a
real step in the upload rather than a decoration. A file is dirty when it carries the EICAR test
string — the standard harmless signature every real scanner flags — or when the ``infected-upload``
Lab switch is on, which condemns everything so the refusal path can be exercised. Ported from the
Java ``MalwareScanner``.
"""

from __future__ import annotations

import logging

from lendflow.core.faults import FaultKeys, faults

log = logging.getLogger(__name__)

# The EICAR anti-malware test file, split so this source is not itself flagged.
_EICAR = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-" + "ANTIVIRUS-TEST-FILE!$H+H*"


def scan(document_id: str, content: bytes) -> str:
    """Return a ``ScanStatus`` value: ``CLEAN`` or ``INFECTED``."""
    if _infected(content):
        log.warning("upload refused by the scanner id=%s bytes=%d", document_id, len(content))
        return "INFECTED"
    return "CLEAN"


def _infected(content: bytes) -> bool:
    if faults.enabled(FaultKeys.INFECTED_UPLOAD):
        return True
    # A signature can sit anywhere in the file; decode latin-1 so any bytes round-trip to text.
    return _EICAR in content.decode("latin-1", errors="ignore")
