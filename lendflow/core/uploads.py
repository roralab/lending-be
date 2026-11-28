"""Upload checks of design sections 6.2 and 6.3: type, size and the minimum image size.

Ported from the Java ``Uploads``. The browser's declared content type is a claim, not a fact, so
the bytes are sniffed from their leading magic numbers and must agree — otherwise an executable
renamed ``payslip.pdf`` would be filed as a payslip. Image dimensions are read with Pillow.
"""

from __future__ import annotations

import io
import re

from fastapi import UploadFile
from PIL import Image

from lendflow.core.errors import ApiException
from lendflow.core.faults import FaultKeys, faults
from lendflow.core.messages import msg
from lendflow.domains.customer import rules

# 15 MB: what the upload-size-off fault lets through.
_FAULTY_MAX_BYTES = 15 * 1024 * 1024


def _fail(code: str, message: str, field: str, field_message: str) -> ApiException:
    return ApiException(422, code, message, fields={field: field_message})


def sniff(content: bytes) -> str:
    """What the bytes actually are, from the leading magic numbers; "" when unrecognised."""
    if len(content) < 8:
        return ""
    if content[0] == 0xFF and content[1] == 0xD8 and content[2] == 0xFF:
        return "image/jpeg"
    if content[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if content[:5] == b"%PDF-":
        return "application/pdf"
    return ""


def safe_file_name(original: str | None) -> str:
    """A name safe to show, to store and to put in an object key (ported from ``Uploads``)."""
    name = original or ""
    slash = max(name.rfind("/"), name.rfind("\\"))
    if slash >= 0:
        name = name[slash + 1 :]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    extension = ""
    # A leading dot is an extension with nothing in front of it, not a hidden file.
    dot = name.rfind(".")
    if dot >= 0 and len(name) - dot <= 6:
        extension = re.sub(r"[^.a-z0-9]", "", name[dot:].lower())
        name = name[:dot]
    name = re.sub(r"-{2,}", "-", re.sub(r"[^A-Za-z0-9 ._-]", "-", name)).strip()
    if not name:
        name = "upload"
    room = rules.DOC_MAX_FILE_NAME - len(extension)
    if len(name) > room:
        name = name[: max(1, room)]
    return name + extension


async def image(file: UploadFile | None, field: str, required_message_key: str) -> bytes:
    """An ID photo or selfie: JPG or PNG, at most 5 MB, at least 800 x 500 pixels."""
    if file is None or not file.filename:
        raise _fail("VALIDATION", msg(required_message_key), field, msg(required_message_key))
    if file.content_type not in rules.IMAGE_TYPES:
        raise _fail("IMAGE_TYPE", msg("IMAGE_TYPE"), field, msg("IMAGE_TYPE"))
    content = await file.read()
    limit = (
        _FAULTY_MAX_BYTES if faults.enabled(FaultKeys.UPLOAD_SIZE_OFF) else rules.IMAGE_MAX_BYTES
    )
    if len(content) > limit:
        raise _fail("IMAGE_TOO_LARGE", msg("IMAGE_TOO_LARGE"), field, msg("IMAGE_TOO_LARGE"))
    try:
        with Image.open(io.BytesIO(content)) as img:
            width, height = img.size
        readable = True
    except Exception:
        readable = False
        width = height = 0
    if not readable or sniff(content) != file.content_type:
        raise _fail("IMAGE_TYPE", msg("IMAGE_TYPE"), field, msg("IMAGE_TYPE"))
    if max(width, height) < rules.IMAGE_MIN_WIDTH or min(width, height) < rules.IMAGE_MIN_HEIGHT:
        raise _fail("IMAGE_TOO_SMALL", msg("IMAGE_TOO_SMALL"), field, msg("IMAGE_TOO_SMALL"))
    return content


async def document(file: UploadFile | None) -> bytes:
    """A supporting document: JPG, PNG or PDF, at most 10 MB, and really that type."""
    if file is None or not file.filename:
        raise _fail("VALIDATION", msg("DOC_TYPE"), "file", msg("DOC_TYPE"))
    if file.content_type not in rules.DOC_TYPES:
        raise _fail("DOC_TYPE", msg("DOC_TYPE"), "file", msg("DOC_TYPE"))
    content = await file.read()
    limit = _FAULTY_MAX_BYTES if faults.enabled(FaultKeys.UPLOAD_SIZE_OFF) else rules.DOC_MAX_BYTES
    if len(content) > limit:
        raise _fail("DOC_TOO_LARGE", msg("DOC_TOO_LARGE"), "file", msg("DOC_TOO_LARGE"))
    if sniff(content) != file.content_type:
        raise _fail("DOC_TYPE", msg("DOC_TYPE"), "file", msg("DOC_TYPE"))
    return content
