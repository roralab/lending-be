"""What the bank already knows about a customer as a borrower (design section 2, feedback loop).

Worked out from the contracts each time it is asked for, so it can never disagree with them.
Ported from the Java ``CreditProfileService``.
"""

from __future__ import annotations

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.domains.banker.schemas import CreditProfileView
from lendflow.domains.customer.enums import OnboardingStatus
from lendflow.domains.loan import contracts, schedules
from lendflow.domains.loan.enums import ContractStatus
from lendflow.models.contract import Contract
from lendflow.models.credit_history import CreditHistory
from lendflow.models.customer import Customer
from lendflow.models.kyc_case import KycCase

_LIVE = (ContractStatus.PENDING_DISBURSEMENT, ContractStatus.ACTIVE, ContractStatus.OVERDUE)
_FINISHED = (ContractStatus.CLOSED, ContractStatus.SETTLED)


async def _verified_by(session: AsyncSession, customer_id: str) -> str | None:
    cases = (await session.exec(select(KycCase).where(KycCase.customer_id == customer_id))).all()
    for case in cases:
        made = case.decision or {}
        if made.get("decision") == "VERIFIED":
            return made.get("decidedBy")
    return None


async def for_customer(session: AsyncSession, customer: Customer) -> CreditProfileView:
    rows = (await session.exec(select(Contract).where(Contract.customer_id == customer.id))).all()
    history = {
        row.contract_no: row.max_dpd
        for row in (
            await session.exec(
                select(CreditHistory).where(CreditHistory.customer_id == customer.id)
            )
        ).all()
    }
    worst = {c.contract_no: max(c.dpd, history.get(c.contract_no, 0)) for c in rows}
    live = [c for c in rows if c.status in _LIVE]
    outstanding = 0
    for contract in live:
        items = await contracts.schedule_of(session, contract.contract_no)
        outstanding += schedules.outstanding_principal(items)
    return CreditProfileView(
        customer_id=customer.id,
        verified=customer.status == OnboardingStatus.VERIFIED,
        kyc_decided_by=await _verified_by(session, customer.id),
        outstanding_total=outstanding,
        monthly_commitment=sum(c.emi for c in live),
        has_overdue=any(c.status == ContractStatus.OVERDUE for c in rows),
        max_dpd=max(worst.values(), default=0),
        settled_on_time=sum(1 for c in rows if c.status in _FINISHED and not worst[c.contract_no]),
        active_contracts=len(live),
        updated_at=None,
    )
