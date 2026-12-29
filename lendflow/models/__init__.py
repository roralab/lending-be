"""SQLModel table definitions.

Importing this package registers every table on ``SQLModel.metadata`` (used by Alembic
autogenerate and by the test ``create_all``). Add new table modules to the imports below.
"""

from __future__ import annotations

from lendflow.models.appraisal import Appraisal
from lendflow.models.banker_application import BankerApplication
from lendflow.models.collateral import Collateral
from lendflow.models.collateral_pledge import CollateralPledge
from lendflow.models.contract import Contract
from lendflow.models.credit_history import CreditHistory
from lendflow.models.customer import Customer
from lendflow.models.decision_log import DecisionLog
from lendflow.models.disbursement import DisbursementOrder, EodRun
from lendflow.models.document import DocumentRecord
from lendflow.models.ekyc_attempt import EkycAttempt
from lendflow.models.idempotency import IdempotencyRecord
from lendflow.models.ids import IdSequence
from lendflow.models.kyc_case import KycCase
from lendflow.models.loan import LoanRequest
from lendflow.models.loan_draft import LoanDraft
from lendflow.models.notification import Notification
from lendflow.models.otp import OtpChallenge
from lendflow.models.outbox import OutboxEntry
from lendflow.models.payment import Payment
from lendflow.models.processed_event import ProcessedEvent
from lendflow.models.schedule_item import ScheduleItem
from lendflow.models.system_config import SystemConfig

__all__ = [
    "Appraisal",
    "BankerApplication",
    "Collateral",
    "CollateralPledge",
    "Contract",
    "CreditHistory",
    "Customer",
    "DecisionLog",
    "DisbursementOrder",
    "DocumentRecord",
    "EkycAttempt",
    "EodRun",
    "IdSequence",
    "IdempotencyRecord",
    "KycCase",
    "LoanDraft",
    "LoanRequest",
    "Notification",
    "OtpChallenge",
    "OutboxEntry",
    "Payment",
    "ProcessedEvent",
    "ScheduleItem",
    "SystemConfig",
]
