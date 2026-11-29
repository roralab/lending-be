"""Small query helpers over the document table, shared by the services and the view mapper."""

from __future__ import annotations

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.models.document import DocumentRecord


async def onboarding_documents(session: AsyncSession, customer_id: str) -> list[DocumentRecord]:
    """Live onboarding documents (not collateral), oldest first."""
    rows = (
        await session.exec(
            select(DocumentRecord)
            .where(DocumentRecord.customer_id == customer_id)
            .where(col(DocumentRecord.deleted).is_(False))
            .where(col(DocumentRecord.collateral_id).is_(None))
            .order_by(col(DocumentRecord.uploaded_at))
        )
    ).all()
    return list(rows)


async def documents_of_type(
    session: AsyncSession, customer_id: str, doc_type: str, scope: str | None
) -> list[DocumentRecord]:
    rows = (
        await session.exec(
            select(DocumentRecord)
            .where(DocumentRecord.customer_id == customer_id)
            .where(DocumentRecord.type == doc_type)
            .where(col(DocumentRecord.deleted).is_(False))
        )
    ).all()
    return [row for row in rows if row.collateral_id == scope]


async def find_document(
    session: AsyncSession, document_id: str, customer_id: str
) -> DocumentRecord | None:
    row = await session.get(DocumentRecord, document_id)
    if row is None or row.customer_id != customer_id or row.deleted:
        return None
    return row


async def collateral_documents(session: AsyncSession, collateral_id: str) -> list[DocumentRecord]:
    rows = (
        await session.exec(
            select(DocumentRecord)
            .where(DocumentRecord.collateral_id == collateral_id)
            .where(col(DocumentRecord.deleted).is_(False))
            .order_by(col(DocumentRecord.uploaded_at))
        )
    ).all()
    return list(rows)
