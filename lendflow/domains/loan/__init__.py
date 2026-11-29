"""The loan domain (app C): contracts, signing, disbursement, payments and end-of-day.

A port of the Java ``loan-api``. In this monolith the customer's contract copy and C's contract are
one ``Contract`` row: the customer endpoints and the operations endpoints read the same source, so
there is no cross-service sync for a contract's own state. Events are still published for the Lab
journey and for B's credit-profile feedback.
"""

from __future__ import annotations

from lendflow.domains.loan.router import router

__all__ = ["router"]
