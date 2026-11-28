"""Event catalog.

The 17 business events plus the system event that moves the business date, and the topic each
belongs to. Ported from the Java `event/EventTypes` and `event/Topics`. Topics are retained as a
logical grouping (used by the lab and the dead-letter view) even though there is no Kafka broker;
the in-process dispatcher routes by event type.
"""

from __future__ import annotations

# Customer
CUSTOMER_ONBOARDING_SUBMITTED = "customer.onboarding_submitted"
CUSTOMER_DOCUMENTS_RESUBMITTED = "customer.documents_resubmitted"
CUSTOMER_KYC_DECIDED = "customer.kyc_decided"

# Loan
LOAN_REQUESTED = "loan.requested"
LOAN_ASSESSED = "loan.assessed"
LOAN_DECIDED = "loan.decided"
LOAN_OFFER_RESPONDED = "loan.offer_responded"
LOAN_WITHDRAWN = "loan.withdrawn"

# Contract
CONTRACT_READY_FOR_SIGNING = "contract.ready_for_signing"
CONTRACT_SIGNED = "contract.signed"
LOAN_DISBURSED = "loan.disbursed"
LOAN_REPAYMENT_RECEIVED = "loan.repayment_received"
LOAN_STATUS_CHANGED = "loan.status_changed"

# Payment
PAYMENT_INITIATED = "payment.initiated"

# Collateral
COLLATERAL_APPRAISED = "collateral.appraised"
COLLATERAL_PLEDGED = "collateral.pledged"
COLLATERAL_RELEASED = "collateral.released"

# System
SYSTEM_BUSINESS_DATE_CHANGED = "system.business_date_changed"

# Topic names (design section 5). Every topic has a matching ``.dlq``.
TOPIC_CUSTOMER = "lendflow.customer.v1"
TOPIC_LOAN = "lendflow.loan.v1"
TOPIC_CONTRACT = "lendflow.contract.v1"
TOPIC_PAYMENT = "lendflow.payment.v1"
TOPIC_COLLATERAL = "lendflow.collateral.v1"
TOPIC_SYSTEM = "lendflow.system.v1"
DLQ_SUFFIX = ".dlq"

_TOPIC_BY_EVENT_TYPE: dict[str, str] = {
    CUSTOMER_ONBOARDING_SUBMITTED: TOPIC_CUSTOMER,
    CUSTOMER_DOCUMENTS_RESUBMITTED: TOPIC_CUSTOMER,
    CUSTOMER_KYC_DECIDED: TOPIC_CUSTOMER,
    LOAN_REQUESTED: TOPIC_LOAN,
    LOAN_ASSESSED: TOPIC_LOAN,
    LOAN_DECIDED: TOPIC_LOAN,
    LOAN_OFFER_RESPONDED: TOPIC_LOAN,
    LOAN_WITHDRAWN: TOPIC_LOAN,
    CONTRACT_READY_FOR_SIGNING: TOPIC_CONTRACT,
    CONTRACT_SIGNED: TOPIC_CONTRACT,
    LOAN_DISBURSED: TOPIC_CONTRACT,
    LOAN_REPAYMENT_RECEIVED: TOPIC_CONTRACT,
    LOAN_STATUS_CHANGED: TOPIC_CONTRACT,
    PAYMENT_INITIATED: TOPIC_PAYMENT,
    COLLATERAL_APPRAISED: TOPIC_COLLATERAL,
    COLLATERAL_PLEDGED: TOPIC_COLLATERAL,
    COLLATERAL_RELEASED: TOPIC_COLLATERAL,
    SYSTEM_BUSINESS_DATE_CHANGED: TOPIC_SYSTEM,
}


def topic_for(event_type: str) -> str:
    topic = _TOPIC_BY_EVENT_TYPE.get(event_type)
    if topic is None:
        raise ValueError(f"No topic configured for event type {event_type}")
    return topic


def all_event_types() -> frozenset[str]:
    """Every event type the system knows, which is also every schema that must exist."""
    return frozenset(_TOPIC_BY_EVENT_TYPE)
