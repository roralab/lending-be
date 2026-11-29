"""One instalment of the repayment plan (design section 8.1, ``schedule_items``).

Ported from the Java ``ScheduleItem``.
"""

from __future__ import annotations

from datetime import date

from sqlmodel import Field, SQLModel


class ScheduleItem(SQLModel, table=True):
    __tablename__ = "schedule_items"

    id: int | None = Field(default=None, primary_key=True)
    contract_no: str = Field(max_length=24, index=True)
    no: int
    due_date: date
    principal: int
    interest: int
    paid_principal: int = Field(default=0)
    paid_interest: int = Field(default=0)

    def unpaid(self) -> int:
        return self.principal + self.interest - self.paid_principal - self.paid_interest

    def unpaid_interest(self) -> int:
        return self.interest - self.paid_interest

    def unpaid_principal(self) -> int:
        return self.principal - self.paid_principal

    def status_on(self, today: date, disbursed: bool) -> str:
        if not disbursed:
            return "UPCOMING"
        if self.unpaid() <= 0:
            return "PAID"
        if self.due_date < today:
            return "OVERDUE"
        if self.due_date == today:
            return "DUE"
        return "PARTIAL" if self.paid_principal + self.paid_interest > 0 else "UPCOMING"
