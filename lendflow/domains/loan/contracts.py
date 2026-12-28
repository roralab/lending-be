"""Creating a contract from an approved application and recording the signature.

Design sections 6.8 and 7.3 (events 9 and 10). Ported from the Java ``loan-api`` ``ContractService``
and the customer-api ``ContractService`` signing flow, unified onto one ``Contract`` row.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate, money
from lendflow.core.dates import days_between
from lendflow.core.errors import ApiException
from lendflow.core.ids import next_id
from lendflow.core.messages import msg
from lendflow.domains.customer import notifications, otp
from lendflow.domains.customer.enums import OtpPurpose
from lendflow.domains.loan import calculator, events, schedules
from lendflow.domains.loan.enums import ContractStatus
from lendflow.domains.loan.schemas import SettlementQuote, SignRequest
from lendflow.models.collateral_pledge import CollateralPledge
from lendflow.models.contract import Contract
from lendflow.models.loan import LoanRequest
from lendflow.models.otp import OtpChallenge
from lendflow.models.schedule_item import ScheduleItem

log = logging.getLogger(__name__)

SIGN_WINDOW_DAYS = 7


async def schedule_of(session: AsyncSession, contract_no: str) -> list[ScheduleItem]:
    rows = (
        await session.exec(
            select(ScheduleItem)
            .where(ScheduleItem.contract_no == contract_no)
            .order_by(col(ScheduleItem.no))
        )
    ).all()
    return list(rows)


async def require(session: AsyncSession, contract_no: str) -> Contract:
    contract = await session.get(Contract, contract_no)
    if contract is None:
        raise ApiException.not_found("Contract")
    return contract


async def create_from_decision(
    session: AsyncSession,
    *,
    customer_id: str,
    application_id: str,
    product: str,
    amount: int,
    term_months: int,
    annual_rate: float,
    fee: int,
    collateral_id: str | None,
    borrower_name: str | None,
) -> Contract:
    existing = (
        await session.exec(select(Contract).where(Contract.application_id == application_id))
    ).first()
    if existing is not None:
        return existing

    today = businessdate.today()
    resolved_fee = fee if fee > 0 else money.disbursement_fee(amount)
    contract = Contract(
        contract_no=await next_id(session, "CTR"),
        application_id=application_id,
        customer_id=customer_id,
        borrower_name=borrower_name,
        product=product,
        principal=amount,
        rate=annual_rate,
        term_months=term_months,
        fee=resolved_fee,
        net_amount=amount - resolved_fee,
        emi=calculator.instalment(amount, annual_rate, term_months),
        created_at=datetime.now(UTC),
        created_on=today,
        sign_deadline=today + timedelta(days=SIGN_WINDOW_DAYS),
        collateral_id=collateral_id,
    )
    session.add(contract)
    # Indicative plan assumes the money goes out today; it is rebuilt on disbursement.
    items = calculator.build_schedule(contract, calculator.first_due_date(today))
    session.add_all(items)

    if collateral_id is not None:
        pledge = await session.get(CollateralPledge, collateral_id)
        if pledge is not None:
            pledge.contract_no = contract.contract_no
            session.add(pledge)

    loan_request = await session.get(LoanRequest, application_id)
    if loan_request is not None:
        loan_request.contract_no = contract.contract_no
        loan_request.syncing = False
        session.add(loan_request)

    await events.ready_for_signing(session, contract, items)
    await notifications.add(
        session,
        customer_id,
        "Your contract is ready to sign",
        f"Review and sign contract {contract.contract_no}.",
        f"/app/contracts/{contract.contract_no}",
    )
    log.info(
        "contract created contractNo=%s applicationId=%s", contract.contract_no, application_id
    )
    return contract


def _require_signable(contract: Contract) -> None:
    # The end of day marks it expired; until that has run, the deadline alone is enough.
    if contract.status == ContractStatus.EXPIRED or (
        contract.status == ContractStatus.PENDING_SIGNATURE
        and contract.sign_deadline < businessdate.today()
    ):
        raise ApiException.conflict("CONTRACT_EXPIRED")
    if contract.status != ContractStatus.PENDING_SIGNATURE:
        raise ApiException.conflict("CONTRACT_ALREADY_SIGNED")


async def request_signing_code(session: AsyncSession, customer, contract_no: str):
    contract = await _require_owned(session, customer, contract_no)
    _require_signable(contract)
    challenge = await otp.create(
        session, OtpPurpose.SIGN, contract.contract_no, customer.phone, customer.email
    )
    await session.commit()
    return otp.view(challenge)


async def sign(session: AsyncSession, customer, contract_no: str, request: SignRequest) -> Contract:
    contract = await _require_owned(session, customer, contract_no)
    _require_signable(contract)
    if contract.signed_at is not None:
        raise ApiException.conflict("CONTRACT_ALREADY_SIGNED")
    if not request.agree:
        raise ApiException(
            422,
            "VALIDATION",
            msg("CONTRACT_TERMS_REQUIRED"),
            fields={"agree": msg("CONTRACT_TERMS_REQUIRED")},
        )
    challenge = await session.get(OtpChallenge, request.challenge_id or "")
    if (
        challenge is None
        or challenge.purpose != OtpPurpose.SIGN
        or challenge.subject != contract.contract_no
    ):
        raise ApiException.not_found("Code request")
    await otp.verify(session, challenge, request.code)

    contract.signed_at = datetime.now(UTC)
    contract.status = ContractStatus.SIGNED
    session.add(contract)
    items = await schedule_of(session, contract.contract_no)
    await events.contract_signed(session, contract, contract.signed_at.isoformat())
    await events.status_changed(session, contract, items, "SIGNED", None)
    await session.commit()
    log.info("contract signed contractNo=%s customerId=%s", contract.contract_no, customer.id)
    return contract


async def _require_owned(session: AsyncSession, customer, contract_no: str) -> Contract:
    contract = await require(session, contract_no)
    if contract.customer_id != customer.id:
        raise ApiException.not_found("Contract")
    return contract


def settlement_quote(contract: Contract, items: list[ScheduleItem]) -> SettlementQuote:
    """Early-settlement figure (6.9): principal, interest to today, overdue and fee."""
    today = businessdate.today()
    principal = schedules.outstanding_principal(items)
    fallback = contract.disbursed_on or today
    interest_from = schedules.last_due_date(items, today, fallback)
    days = max(0, days_between(interest_from, today))
    accrued = calculator.accrued_interest(principal, contract.rate, days)
    overdue_int = schedules.overdue_interest(items, today)
    penalty = contract.penalty_outstanding()
    fee_rate = calculator.settlement_fee_rate(contract, today)
    fee = calculator.settlement_fee(principal, fee_rate)
    overdue = schedules.overdue_amount(items, today, penalty)
    total = principal + accrued + overdue_int + penalty + fee
    return SettlementQuote(
        as_of=today.isoformat(),
        outstanding_principal=principal,
        accrued_interest=accrued + overdue_int,
        overdue_amount=overdue,
        penalty=penalty,
        fee_rate=fee_rate,
        fee=fee,
        total=total,
    )


def require_payable(contract: Contract) -> None:
    if not contract.is_live():
        raise ApiException.conflict("PAYMENT_NOT_ALLOWED")


async def list_for_customer(session: AsyncSession, customer_id: str) -> list[Contract]:
    rows = (
        await session.exec(
            select(Contract)
            .where(Contract.customer_id == customer_id)
            .order_by(col(Contract.created_at).desc())
        )
    ).all()
    return list(rows)
