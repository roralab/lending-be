"""Uploading and removing supporting documents (design section 6.3).

Ported from the Java ``DocumentService``. Each upload is validated, scanned, de-duplicated and
only then stored; nothing dirty is ever written down, and a file a banker already refused cannot
be sent again.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from fastapi import UploadFile
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import scanner, uploads
from lendflow.core.errors import ApiException
from lendflow.core.ids import next_id
from lendflow.core.messages import msg
from lendflow.core.storage import get_object_store
from lendflow.domains.customer import repo, rules
from lendflow.domains.customer.ekyc import require_status
from lendflow.domains.customer.enums import DocType, OnboardingStatus
from lendflow.domains.customer.schemas import DocumentItem
from lendflow.domains.customer.views import document_view
from lendflow.models.customer import Customer
from lendflow.models.document import DRAFT_COLLATERAL, DocumentRecord


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _extension_of(file_name: str) -> str:
    dot = file_name.rfind(".")
    return file_name[dot:] if dot > 0 else ""


async def upload(
    session: AsyncSession, customer: Customer, doc_type: DocType, file: UploadFile
) -> DocumentItem:
    if doc_type.is_collateral_document:
        require_status(customer, OnboardingStatus.VERIFIED)
    else:
        require_status(customer, OnboardingStatus.EKYC_PASSED, OnboardingStatus.INFO_REQUESTED)

    content = await uploads.document(file)
    scope = DRAFT_COLLATERAL if doc_type.is_collateral_document else None
    same_type = await repo.documents_of_type(session, customer.id, doc_type, scope)
    if len(same_type) >= rules.DOC_MAX_FILES_PER_TYPE:
        raise ApiException(422, "DOC_LIMIT", msg("DOC_LIMIT"), fields={"file": msg("DOC_LIMIT")})

    # Sending the same file twice is the commonest mistake, and quietly eats the five slots. Say so
    # — but only within the same round: once the bank has asked again, the same file is allowed.
    this_round = customer.status == OnboardingStatus.INFO_REQUESTED
    content_hash = _sha256(content)
    if any(
        d.after_info_request == this_round and d.content_hash == content_hash for d in same_type
    ):
        raise ApiException(
            409, "DOC_DUPLICATE", msg("DOC_DUPLICATE"), fields={"file": msg("DOC_DUPLICATE")}
        )
    # Unless an officer refused those exact bytes: sending them again is not an answer to that.
    if any(d.refused and d.content_hash == content_hash for d in same_type):
        raise ApiException(
            409,
            "DOC_REFUSED_BEFORE",
            msg("DOC_REFUSED_BEFORE"),
            fields={"file": msg("DOC_REFUSED_BEFORE")},
        )

    document_id = await next_id(session, "DOC")
    file_name = uploads.safe_file_name(file.filename)
    now = datetime.now(UTC)

    # Scanned before it is stored, so nothing dirty is ever written down.
    scan_status = scanner.scan(document_id, content)
    if scan_status == "INFECTED":
        raise ApiException(
            422, "DOC_INFECTED", msg("DOC_INFECTED"), fields={"file": msg("DOC_INFECTED")}
        )

    object_path = await get_object_store().put(
        f"{customer.id}/documents/{document_id}{_extension_of(file_name)}",
        content,
        str(file.content_type),
    )
    record = DocumentRecord(
        id=document_id,
        customer_id=customer.id,
        type=doc_type,
        file_name=file_name,
        size=len(content),
        content_type=str(file.content_type),
        object_path=object_path,
        content_hash=content_hash,
        scan_status=scan_status,
        scanned_at=now,
        uploaded_at=now,
        after_info_request=this_round,
        collateral_id=scope,
    )
    session.add(record)
    await session.commit()
    return document_view(record)


async def delete(session: AsyncSession, customer: Customer, document_id: str) -> None:
    record = await repo.find_document(session, document_id, customer.id)
    if record is None:
        raise ApiException.not_found("Document")
    editable = (
        record.collateral_id == DRAFT_COLLATERAL
        or customer.status == OnboardingStatus.EKYC_PASSED
        or (customer.status == OnboardingStatus.INFO_REQUESTED and record.after_info_request)
    )
    if not editable:
        raise ApiException.conflict("INVALID_TRANSITION")
    record.deleted = True
    session.add(record)
    await session.commit()
