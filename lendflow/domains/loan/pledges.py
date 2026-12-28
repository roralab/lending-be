"""Registering and releasing the security over collateral (design 6.10 and 7.4, events 16 and 17).

One person registers it, a different one confirms it, and it is released within five working days of
the loan ending. Ported from the Java ``PledgeService``.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from sqlmodel import col, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import audit, businessdate
from lendflow.core.dates import add_working_days, is_iso_date
from lendflow.core.errors import ApiException
from lendflow.domains.loan import contracts, events
from lendflow.domains.loan.enums import ContractStatus, PledgeStatus
from lendflow.models.collateral_pledge import CollateralPledge
from lendflow.models.contract import Contract

log = logging.getLogger(__name__)

RELEASE_SLA_WORKING_DAYS = 5
_REGISTRATION_NO_MIN = 3
_REGISTRATION_NO_MAX = 32


async def record_appraisal(
    session: AsyncSession, customer_id: str, application_id: str | None, payload: dict[str, Any]
) -> None:
    """B answered about a collateral: remember it so the security can be registered later."""
    collateral_id = payload["collateralId"]
    pledge = await session.get(CollateralPledge, collateral_id)
    if pledge is None:
        pledge = CollateralPledge(
            collateral_id=collateral_id,
            customer_id=customer_id,
            application_id=application_id,
            type=payload["collateralType"],
        )
    elif pledge.status != PledgeStatus.APPRAISED:
        return  # Already being registered: a later word about the valuation changes nothing.
    pledge.status = PledgeStatus(payload["outcome"])
    pledge.value = payload.get("value") or None
    pledge.max_ltv = payload.get("maxLtv")
    pledge.max_amount = payload.get("maxAmount") or None
    valid_until = payload.get("validUntil")
    pledge.valid_until = date.fromisoformat(valid_until) if valid_until else None
    contract = (
        await session.exec(select(Contract).where(Contract.collateral_id == collateral_id))
    ).first()
    if contract is not None:
        pledge.contract_no = contract.contract_no
    session.add(pledge)


async def awaiting(session: AsyncSession) -> list[CollateralPledge]:
    """Both halves of the job: signed loans to register, and registrations to confirm."""
    rows = (
        await session.exec(
            select(CollateralPledge)
            .join(Contract, col(Contract.contract_no) == col(CollateralPledge.contract_no))
            .where(
                or_(
                    col(CollateralPledge.status) == PledgeStatus.PENDING_PLEDGE,
                    (col(CollateralPledge.status) == PledgeStatus.APPRAISED)
                    & (col(Contract.status) == ContractStatus.SIGNED),
                )
            )
            .order_by(col(CollateralPledge.collateral_id))
        )
    ).all()
    return list(rows)


async def register(
    session: AsyncSession,
    contract_no: str,
    *,
    registration_no: str | None,
    registered_on: str | None,
    note: str | None,
    maker: str,
    roles: list[str],
) -> CollateralPledge:
    contract = await contracts.require(session, contract_no)
    pledge = await _require(session, contract)
    if contract.status != ContractStatus.SIGNED:
        raise ApiException.invalid_transition(contract.status)
    if pledge.status != PledgeStatus.APPRAISED:
        raise ApiException.invalid_transition(pledge.status)

    number = (registration_no or "").strip()
    fields: dict[str, str] = {}
    if not _REGISTRATION_NO_MIN <= len(number) <= _REGISTRATION_NO_MAX:
        fields["registrationNo"] = (
            f"Enter the registration number, {_REGISTRATION_NO_MIN} to {_REGISTRATION_NO_MAX} "
            "characters."
        )
    today = businessdate.today()
    if registered_on is None:
        day = today
    elif not is_iso_date(registered_on):
        day = today
        fields["registeredOn"] = "Enter the date of the registration."
    else:
        day = date.fromisoformat(registered_on)
        if day > today:
            fields["registeredOn"] = "The registration date cannot be in the future."
    if fields:
        raise ApiException.validation(fields)

    pledge.registration_no = number
    pledge.registered_on = day
    pledge.maker = maker
    pledge.status = PledgeStatus.PENDING_PLEDGE
    session.add(pledge)
    _audit(session, pledge, "REGISTERED", PledgeStatus.APPRAISED, maker, roles, note)
    await session.commit()
    log.info("pledge registered collateralId=%s maker=%s", pledge.collateral_id, maker)
    return pledge


async def confirm(
    session: AsyncSession, collateral_id: str, checker: str, roles: list[str]
) -> CollateralPledge:
    pledge = await session.get(CollateralPledge, collateral_id)
    if pledge is None:
        raise ApiException.not_found("Collateral")
    await session.refresh(pledge, with_for_update=True)
    if pledge.status != PledgeStatus.PENDING_PLEDGE or pledge.contract_no is None:
        raise ApiException.invalid_transition(pledge.status)
    if pledge.maker == checker:
        raise ApiException(
            409,
            "MAKER_CHECKER_SAME",
            "The checker cannot be the person who registered the security.",
        )
    contract = await contracts.require(session, pledge.contract_no)
    pledge.checker = checker
    pledge.status = PledgeStatus.PLEDGED
    session.add(pledge)
    await events.collateral_pledged(session, contract, pledge)
    _audit(session, pledge, "CONFIRMED", PledgeStatus.PENDING_PLEDGE, checker, roles)
    await session.commit()
    log.info("pledge confirmed collateralId=%s checker=%s", collateral_id, checker)
    return pledge


async def release(
    session: AsyncSession, contract_no: str, actor: str, roles: list[str]
) -> CollateralPledge:
    contract = await contracts.require(session, contract_no)
    pledge = await _require(session, contract)
    if contract.status not in (ContractStatus.CLOSED, ContractStatus.SETTLED):
        raise ApiException.invalid_transition(contract.status)
    if pledge.status != PledgeStatus.PLEDGED:
        raise ApiException.invalid_transition(pledge.status)
    pledge.status = PledgeStatus.RELEASED
    pledge.released_on = businessdate.today()
    pledge.released_by = actor
    session.add(pledge)
    await events.collateral_released(session, contract, pledge)
    _audit(session, pledge, "RELEASED", PledgeStatus.PLEDGED, actor, roles)
    await session.commit()
    log.info("collateral released collateralId=%s by=%s", pledge.collateral_id, actor)
    return pledge


async def schedule_release(session: AsyncSession, contract: Contract) -> None:
    """Start the release clock when a secured loan ends (R-COL-8)."""
    if contract.collateral_id is None:
        return
    pledge = await session.get(CollateralPledge, contract.collateral_id)
    if pledge is None or pledge.status != PledgeStatus.PLEDGED or pledge.release_due_on:
        return
    pledge.release_due_on = add_working_days(businessdate.today(), RELEASE_SLA_WORKING_DAYS)
    session.add(pledge)


def release_late(pledge: CollateralPledge) -> bool:
    return (
        pledge.status == PledgeStatus.PLEDGED
        and pledge.release_due_on is not None
        and pledge.release_due_on < businessdate.today()
    )


async def _require(session: AsyncSession, contract: Contract) -> CollateralPledge:
    if contract.collateral_id is None:
        raise ApiException(409, "NO_COLLATERAL", "This loan has no collateral.")
    pledge = await session.get(CollateralPledge, contract.collateral_id)
    if pledge is None:
        raise ApiException.not_found("Collateral")
    # Two people may act on it at the same moment: the second one sees what the first one did.
    await session.refresh(pledge, with_for_update=True)
    return pledge


def _audit(
    session: AsyncSession,
    pledge: CollateralPledge,
    action: str,
    previous: str,
    actor: str,
    roles: list[str],
    note: str | None = None,
) -> None:
    audit.record(
        session,
        audit.COLLATERAL,
        pledge.collateral_id,
        action,
        actor=actor,
        roles=roles,
        from_status=previous,
        to_status=pledge.status,
        reason=note,
    )
