"""The security over appraised collateral, as operations manage it (design section 7.4).

Ported from the Java loan ``CollateralRef``. The row appears when B has valued the collateral; a
maker registers the security, a different checker confirms it, and it is released after the loan.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import BigInteger
from sqlmodel import Field, SQLModel


class CollateralPledge(SQLModel, table=True):
    __tablename__ = "collateral_pledges"

    collateral_id: str = Field(primary_key=True, max_length=16)
    customer_id: str = Field(max_length=16, index=True)
    application_id: str | None = Field(default=None, max_length=16, index=True)
    contract_no: str | None = Field(default=None, max_length=24, index=True)
    type: str = Field(max_length=16)
    status: str = Field(default="APPRAISED", max_length=20)
    value: int | None = Field(default=None, sa_type=BigInteger)
    max_ltv: int | None = Field(default=None)
    max_amount: int | None = Field(default=None, sa_type=BigInteger)
    valid_until: date | None = Field(default=None)
    registration_no: str | None = Field(default=None, max_length=32)
    registered_on: date | None = Field(default=None)
    maker: str | None = Field(default=None, max_length=64)
    checker: str | None = Field(default=None, max_length=64)
    release_due_on: date | None = Field(default=None)
    released_on: date | None = Field(default=None)
    released_by: str | None = Field(default=None, max_length=64)
