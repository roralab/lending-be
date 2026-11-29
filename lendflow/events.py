"""Central registration of every domain's in-process event handlers.

Called once at application startup (``create_app``) so the relay delivers events to the right
handlers. Tests reset the dispatcher between cases and call this to re-register.
"""

from __future__ import annotations

from lendflow.domains.banker import events as banker_events
from lendflow.domains.customer import events as customer_events
from lendflow.domains.loan import handlers as loan_handlers


def register_all() -> None:
    customer_events.register_handlers()
    banker_events.register_handlers()
    loan_handlers.register_handlers()
