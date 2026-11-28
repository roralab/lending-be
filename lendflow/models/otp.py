"""One-time code challenges (design section 8.1, ``otp_challenges``).

Used for registration and for signing a contract. The code is stored only as a hash; ``send_times``
keeps the epoch-millisecond timestamp of every code sent for the three-per-fifteen-minutes resend
rule. Ported from the Java ``OtpChallenge`` entity.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class OtpChallenge(SQLModel, table=True):
    __tablename__ = "otp_challenges"

    id: str = Field(primary_key=True, max_length=16)
    purpose: str = Field(max_length=16)
    # Customer id for REGISTER, contract number for SIGN.
    subject: str = Field(max_length=32, index=True)
    phone: str = Field(max_length=10)
    code_hash: str = Field(max_length=128)
    sent_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    expires_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    wrong_attempts: int = Field(default=0)
    locked_until: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )
    send_times: list[int] = Field(
        default_factory=list, sa_column=Column(JSONColumn, nullable=False)
    )
    used: bool = Field(default=False)
