"""HTTP routes of the loan domain.

Customer-facing contract endpoints (``apps/customer-web``) and operations endpoints
(``apps/loan-ops-web``). ``GET /api/contracts`` and ``GET /api/contracts/{no}`` are shared paths,
so they answer by role: an operations user sees the ops shape, a customer sees their own.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import col, select

from lendflow.core.db import SessionDep
from lendflow.core.errors import ApiException
from lendflow.core.security import CurrentUser, Principal, Roles, require_roles
from lendflow.domains.customer.deps import current_customer
from lendflow.domains.customer.schemas import OtpChallengeView
from lendflow.domains.loan import contracts as contract_service
from lendflow.domains.loan import disbursement, eod, pledges, repayment, views
from lendflow.domains.loan.enums import PaymentType
from lendflow.domains.loan.schemas import (
    CollateralView,
    ContractDetail,
    ContractSummary,
    ContractView,
    CustomerPaymentView,
    DisbursementCreateRequest,
    EodRunView,
    OpsPaymentRequest,
    OpsPaymentView,
    OrderView,
    PaymentRequest,
    PledgeRequest,
    RejectRequest,
    SettlementQuote,
    SignRequest,
)
from lendflow.models.contract import Contract

router = APIRouter(tags=["loan"])

OpsMaker = Annotated[Principal, Depends(require_roles(Roles.OPS_MAKER, Roles.ADMIN))]
OpsChecker = Annotated[Principal, Depends(require_roles(Roles.OPS_CHECKER, Roles.ADMIN))]
OpsUser = Annotated[
    Principal, Depends(require_roles(Roles.OPS_MAKER, Roles.OPS_CHECKER, Roles.ADMIN))
]

_OPS_ROLES = (Roles.OPS_MAKER, Roles.OPS_CHECKER, Roles.ADMIN)


def _is_ops(principal: Principal) -> bool:
    return principal.has_any(*_OPS_ROLES)


# ---------------- shared, role-aware ----------------


@router.get("/api/contracts", response_model=None)
async def list_contracts(
    principal: CurrentUser, session: SessionDep, status: str | None = None
) -> list[ContractSummary] | list[ContractView]:
    if _is_ops(principal):
        query = select(Contract)
        if status:
            query = query.where(Contract.status == status)
        rows = (await session.exec(query.order_by(col(Contract.contract_no).desc()))).all()
        return [await views.ops_summary(session, c) for c in rows]
    customer = await current_customer(principal, session)
    rows = await contract_service.list_for_customer(session, customer.id)
    return [await views.customer_contract(session, c) for c in rows]


@router.get("/api/contracts/{contract_no}", response_model=None)
async def get_contract(
    contract_no: str, principal: CurrentUser, session: SessionDep
) -> ContractDetail | ContractView:
    contract = await contract_service.require(session, contract_no)
    if _is_ops(principal):
        return await views.ops_detail(session, contract)
    customer = await current_customer(principal, session)
    if contract.customer_id != customer.id:
        raise ApiException.not_found("Contract")
    return await views.customer_contract(session, contract)


@router.get("/api/contracts/{contract_no}/settlement-quote")
async def settlement_quote(
    contract_no: str, principal: CurrentUser, session: SessionDep
) -> SettlementQuote:
    if not _is_ops(principal):
        customer = await current_customer(principal, session)
        contract = await contract_service.require(session, contract_no)
        if contract.customer_id != customer.id:
            raise ApiException.not_found("Contract")
    return await repayment.settlement_quote(session, contract_no)


# ---------------- customer ----------------


@router.post("/api/contracts/{contract_no}/sign/otp")
async def request_signing_code(
    contract_no: str, session: SessionDep, principal: CurrentUser
) -> OtpChallengeView:
    customer = await current_customer(principal, session)
    return await contract_service.request_signing_code(session, customer, contract_no)


@router.post("/api/contracts/{contract_no}/sign")
async def sign_contract(
    contract_no: str, body: SignRequest, session: SessionDep, principal: CurrentUser
) -> ContractView:
    customer = await current_customer(principal, session)
    contract = await contract_service.sign(session, customer, contract_no, body)
    return await views.customer_contract(session, contract)


@router.post("/api/payments")
async def pay(
    body: PaymentRequest, session: SessionDep, principal: CurrentUser
) -> CustomerPaymentView:
    customer = await current_customer(principal, session)
    contract = await contract_service.require(session, body.contract_no or "")
    if contract.customer_id != customer.id:
        raise ApiException.not_found("Contract")
    payment = await repayment.pay(
        session,
        contract.contract_no,
        payment_type=body.type,
        requested=body.amount,
        source="CUSTOMER",
    )
    return views.customer_payment(payment)


# ---------------- operations ----------------


@router.get("/api/disbursements")
async def pending_orders(session: SessionDep, _: OpsUser) -> list[OrderView]:
    return [views.order_view(o) for o in await disbursement.pending(session)]


@router.post("/api/contracts/{contract_no}/disbursements")
async def create_order(
    contract_no: str, body: DisbursementCreateRequest, session: SessionDep, maker: OpsMaker
) -> OrderView:
    order = await disbursement.create(session, contract_no, body.note, maker.subject)
    return views.order_view(order)


@router.post("/api/disbursements/{order_id}/approve")
async def approve_order(order_id: str, session: SessionDep, checker: OpsChecker) -> OrderView:
    return views.order_view(await disbursement.approve(session, order_id, checker.subject))


@router.post("/api/disbursements/{order_id}/reject")
async def reject_order(
    order_id: str, body: RejectRequest, session: SessionDep, checker: OpsChecker
) -> OrderView:
    return views.order_view(
        await disbursement.reject(session, order_id, body.reason, checker.subject)
    )


@router.post("/api/contracts/{contract_no}/payments")
async def record_payment(
    contract_no: str, body: OpsPaymentRequest, session: SessionDep, ops: OpsUser
) -> OpsPaymentView:
    payment = await repayment.pay(
        session,
        contract_no,
        payment_type=body.type,
        requested=body.amount,
        source="OPS",
        recorded_by=ops.subject,
        roles=ops.roles,
        note=body.note,
    )
    return await views.ops_payment(session, payment)


@router.post("/api/contracts/{contract_no}/settle")
async def settle(contract_no: str, session: SessionDep, ops: OpsUser) -> OpsPaymentView:
    payment = await repayment.pay(
        session,
        contract_no,
        payment_type=PaymentType.SETTLEMENT,
        source="OPS",
        recorded_by=ops.subject,
        roles=ops.roles,
    )
    return await views.ops_payment(session, payment)


@router.get("/api/pledges")
async def awaiting_pledges(session: SessionDep, _: OpsUser) -> list[CollateralView]:
    return [await views.ops_collateral(session, row) for row in await pledges.awaiting(session)]


@router.post("/api/contracts/{contract_no}/collateral/pledge")
async def register_pledge(
    contract_no: str, body: PledgeRequest, session: SessionDep, maker: OpsMaker
) -> CollateralView:
    pledge = await pledges.register(
        session,
        contract_no,
        registration_no=body.registration_no,
        registered_on=body.registered_on,
        note=body.note,
        maker=maker.subject,
        roles=maker.roles,
    )
    return await views.ops_collateral(session, pledge)


@router.post("/api/pledges/{collateral_id}/confirm")
async def confirm_pledge(
    collateral_id: str, session: SessionDep, checker: OpsChecker
) -> CollateralView:
    pledge = await pledges.confirm(session, collateral_id, checker.subject, checker.roles)
    return await views.ops_collateral(session, pledge)


@router.post("/api/contracts/{contract_no}/collateral/release")
async def release_collateral(
    contract_no: str, session: SessionDep, maker: OpsMaker
) -> CollateralView:
    pledge = await pledges.release(session, contract_no, maker.subject, maker.roles)
    return await views.ops_collateral(session, pledge)


@router.get("/api/eod-runs")
async def eod_runs(session: SessionDep, _: OpsUser) -> list[EodRunView]:
    return [views.eod_run_view(run) for run in await eod.recent_runs(session)]
