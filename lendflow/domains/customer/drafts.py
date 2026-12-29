"""Loans the customer began and did not send (design: ``loan_drafts``).

Kept on the server so coming back works after a sign-out or on another device: one per product,
never validated, dropped when the loan is sent or 30 days after the last change. Ported from the
Java ``LoanDraftService``.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate
from lendflow.core.ids import next_id
from lendflow.domains.customer import repo, rules
from lendflow.domains.customer.enums import Product
from lendflow.domains.customer.schemas import (
    CollateralDraftView,
    LoanDraftInput,
    LoanDraftView,
)
from lendflow.domains.customer.views import document_view
from lendflow.models.customer import Customer
from lendflow.models.document import DRAFT_COLLATERAL, DocumentRecord
from lendflow.models.loan_draft import LoanDraft

log = logging.getLogger(__name__)


def _blank_to_none(value: str | None) -> str | None:
    return None if value is None or not value.strip() else value


async def _keep_or_delete(session: AsyncSession, draft: LoanDraft) -> bool:
    """True while the draft is still within its life; an expired one is deleted on the way past."""
    if not (draft.updated_on + timedelta(days=rules.DRAFT_KEPT_DAYS)) < businessdate.today():
        return True
    await _drop(session, draft)
    return False


async def _drop(session: AsyncSession, draft: LoanDraft) -> None:
    """Delete the draft and the files uploaded for it. Left behind, a file nobody can see would
    refuse the same file as a duplicate the next time.
    """
    if draft.product == Product.SL:
        for document in await repo.draft_collateral_documents(session, draft.customer_id):
            document.deleted = True
            session.add(document)
    await session.delete(draft)


async def _view(session: AsyncSession, draft: LoanDraft) -> LoanDraftView:
    data = draft.data or {}
    collateral = data.get("collateral")
    files = await repo.draft_collateral_documents(session, draft.customer_id) if collateral else []
    kept_until = draft.updated_on + timedelta(days=rules.DRAFT_KEPT_DAYS)
    return LoanDraftView(
        product=draft.product,
        amount=data.get("amount"),
        term_months=data.get("termMonths"),
        purpose=data.get("purpose"),
        step=draft.step,
        collateral=CollateralDraftView.model_validate(
            {**collateral, "documents": [document_view(record) for record in files]}
        )
        if collateral
        else None,
        started_at=draft.started_at.isoformat(),
        updated_at=draft.updated_at.isoformat(),
        kept_until=kept_until.isoformat(),
    )


async def list_drafts(session: AsyncSession, customer: Customer) -> list[LoanDraftView]:
    rows = (
        await session.exec(
            select(LoanDraft)
            .where(LoanDraft.customer_id == customer.id)
            .order_by(col(LoanDraft.updated_at).desc())
        )
    ).all()
    kept = [draft for draft in rows if await _keep_or_delete(session, draft)]
    await session.commit()
    return [await _view(session, draft) for draft in kept]


async def _by_product(
    session: AsyncSession, customer_id: str, product: Product
) -> LoanDraft | None:
    return (
        await session.exec(
            select(LoanDraft)
            .where(LoanDraft.customer_id == customer_id)
            .where(LoanDraft.product == product)
        )
    ).first()


async def find(session: AsyncSession, customer: Customer, product: Product) -> LoanDraftView | None:
    draft = await _by_product(session, customer.id, product)
    if draft is None or not await _keep_or_delete(session, draft):
        await session.commit()
        return None
    return await _view(session, draft)


async def save(
    session: AsyncSession, customer: Customer, product: Product, input_: LoanDraftInput
) -> LoanDraftView:
    now = datetime.now(UTC)
    draft = await _by_product(session, customer.id, product)
    if draft is None:
        draft = LoanDraft(
            id=await next_id(session, "DRF"),
            customer_id=customer.id,
            product=product,
            data={},
            started_at=now,
            updated_at=now,
            updated_on=businessdate.today(),
        )
    collateral = input_.collateral
    draft.data = {
        "amount": input_.amount,
        "termMonths": input_.term_months,
        "purpose": _blank_to_none(input_.purpose),
        "collateral": None
        if collateral is None
        else {
            "type": _blank_to_none(collateral.type),
            "description": _blank_to_none(collateral.description),
            "estimatedValue": collateral.estimated_value,
            "manufactureYear": collateral.manufacture_year,
            "ownership": _blank_to_none(collateral.ownership),
            "documentIds": collateral.document_ids,
        },
    }
    draft.step = _blank_to_none(input_.step)
    draft.updated_at = now
    draft.updated_on = businessdate.today()
    session.add(draft)
    await session.commit()
    return await _view(session, draft)


async def discard(session: AsyncSession, customer: Customer, product: Product) -> None:
    draft = await _by_product(session, customer.id, product)
    if draft is not None:
        await _drop(session, draft)
        await session.commit()


async def expire(session: AsyncSession, today: date) -> int:
    """Drop what has not been touched for 30 days, and files that no saved form holds any more."""
    kept_since = today - timedelta(days=rules.DRAFT_KEPT_DAYS)
    old = (
        await session.exec(select(LoanDraft).where(col(LoanDraft.updated_on) < kept_since))
    ).all()
    for draft in old:
        await _drop(session, draft)
    await session.flush()
    # A day's grace: a file uploaded just now is saved with the form a moment later.
    orphans = (
        await session.exec(
            select(DocumentRecord)
            .where(DocumentRecord.collateral_id == DRAFT_COLLATERAL)
            .where(col(DocumentRecord.deleted).is_(False))
            .where(col(DocumentRecord.uploaded_at) < datetime.now(UTC) - timedelta(days=1))
            .where(
                col(DocumentRecord.customer_id).not_in(
                    select(col(LoanDraft.customer_id)).where(LoanDraft.product == Product.SL)
                )
            )
        )
    ).all()
    for document in orphans:
        document.deleted = True
        session.add(document)
    return len(old)
