"""Resolving the customer behind a bearer token.

Mirrors the Java ``CurrentCustomer``: find the row by the ``customerId`` claim, then by the token
subject, then by the mobile number in ``preferred_username``. A token that resolves to no customer
is treated as unauthenticated.

A token that names its customer never falls back to the mobile number: once that account has been
deleted, the number can belong to someone else.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlmodel import select

from lendflow.core.db import SessionDep
from lendflow.core.errors import ApiException
from lendflow.core.security import CurrentUser
from lendflow.models.customer import Customer


async def current_customer(principal: CurrentUser, session: SessionDep) -> Customer:
    claimed = principal.claims.get("customerId") or principal.subject
    customer = await session.get(Customer, claimed) if claimed else None
    if customer is None and not principal.claims.get("customerId"):
        username = principal.claims.get("preferred_username")
        if username:
            customer = (
                await session.exec(select(Customer).where(Customer.phone == username))
            ).first()
    if customer is None:
        raise ApiException.code_(401, "UNAUTHORIZED")
    return customer


CurrentCustomer = Annotated[Customer, Depends(current_customer)]
