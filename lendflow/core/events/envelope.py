"""The shared event envelope (design section 5).

Money is always an integer amount of VND; an interest rate is a percent per year as a number
(16.0 means 16% p.a.). JSON keys are camelCase to match the original services and the contract
schemas in `contracts/`. Ported from the Java `event/EventEnvelope` and `event/Correlation`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Correlation(_CamelModel):
    """Identifiers that tie events on one customer/application/contract together."""

    customer_id: str | None = None
    application_id: str | None = None
    contract_no: str | None = None
    message_key: str | None = None


class EventEnvelope(_CamelModel):
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str
    schema_version: int = 1
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    business_date: date
    producer: str
    correlation: Correlation
    payload: dict[str, Any]

    def to_json_dict(self) -> dict[str, Any]:
        """Serialize with camelCase keys for storage in the outbox and for the lab view."""
        return self.model_dump(mode="json", by_alias=True)
