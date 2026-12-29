"""The worst a contract has ever been: the highest days past due it reached.

``Contract.dpd`` goes back to zero when the customer catches up, so this keeps what the credit
profile needs.
"""

from __future__ import annotations

from sqlmodel import Field, SQLModel


class CreditHistory(SQLModel, table=True):
    __tablename__ = "credit_history"

    contract_no: str = Field(primary_key=True, max_length=24)
    customer_id: str = Field(max_length=16, index=True)
    max_dpd: int = Field(default=0)
