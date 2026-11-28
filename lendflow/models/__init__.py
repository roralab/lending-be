"""SQLModel table definitions.

Importing this package registers every table on ``SQLModel.metadata`` (used by Alembic
autogenerate and by the test ``create_all``). Add new table modules to the imports below.
"""

from __future__ import annotations

from lendflow.models.customer import Customer
from lendflow.models.document import DocumentRecord
from lendflow.models.ekyc_attempt import EkycAttempt
from lendflow.models.idempotency import IdempotencyRecord
from lendflow.models.ids import IdSequence
from lendflow.models.otp import OtpChallenge
from lendflow.models.outbox import OutboxEntry
from lendflow.models.processed_event import ProcessedEvent
from lendflow.models.system_config import SystemConfig

__all__ = [
    "Customer",
    "DocumentRecord",
    "EkycAttempt",
    "IdSequence",
    "IdempotencyRecord",
    "OtpChallenge",
    "OutboxEntry",
    "ProcessedEvent",
    "SystemConfig",
]
