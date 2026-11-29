"""The loan contract, from signature to settlement (design sections 6.8, 6.9, 7.3).

A port of the Java ``loan-api`` ``Contract``. In the monolith this single row backs both the
customer's view and the operations view. Balances (outstanding, overdue, totals) are computed from
the schedule rather than stored.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import TimestampColumn


class Contract(SQLModel, table=True):
    __tablename__ = "contracts"

    contract_no: str = Field(primary_key=True, max_length=24)
    application_id: str = Field(max_length=16, index=True)
    customer_id: str = Field(max_length=16, index=True)
    borrower_name: str | None = Field(default=None, max_length=120)
    product: str = Field(max_length=4)
    principal: int
    rate: float
    term_months: int
    fee: int
    net_amount: int
    emi: int
    status: str = Field(default="PENDING_SIGNATURE", max_length=24)
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    created_on: date
    sign_deadline: date
    signed_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )
    disbursed_on: date | None = Field(default=None)
    first_due_date: date | None = Field(default=None)
    penalty_accrued: int = Field(default=0)
    penalty_paid: int = Field(default=0)
    dpd: int = Field(default=0)
    debt_group: int = Field(default=1)
    collateral_id: str | None = Field(default=None, max_length=16)
    settled_on: date | None = Field(default=None)
    closed_on: date | None = Field(default=None)
    # Interest accrues from here: the last instalment that fell due, or the disbursement.
    last_due_date: date | None = Field(default=None)

    def penalty_outstanding(self) -> int:
        return self.penalty_accrued - self.penalty_paid

    def is_live(self) -> bool:
        return self.status in ("ACTIVE", "OVERDUE")
