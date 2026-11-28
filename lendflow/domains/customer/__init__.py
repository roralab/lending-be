"""The customer domain (app A): registration, eKYC, onboarding, loans, contracts, payments.

A port of the Java ``customer-api``. The HTTP contract is defined by
``apps/customer-web/src/api`` in the lendflow-web repository and must match it field for field.
"""

from __future__ import annotations

from lendflow.domains.customer.router import router

__all__ = ["router"]
