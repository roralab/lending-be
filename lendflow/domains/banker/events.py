"""Event handlers B registers on the in-process dispatcher (design section 5).

What B learns from A about loans. Registered via ``register_handlers`` so the app can wire them at
startup and tests can re-register after resetting the dispatcher.
"""

from __future__ import annotations

from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core.events import EventEnvelope, on
from lendflow.core.events import types as event_types
from lendflow.domains.banker import assessment


def register_handlers() -> None:
    @on(event_types.LOAN_REQUESTED, name="banker-assess")
    async def _loan_requested(session: AsyncSession, envelope: EventEnvelope) -> None:
        payload = envelope.payload
        application_id = payload.get("applicationId") or envelope.correlation.application_id
        if application_id is None:
            return
        await assessment.intake(
            session, envelope.correlation.customer_id or "", application_id, payload
        )

    @on(event_types.LOAN_WITHDRAWN, name="banker-withdrawn")
    async def _loan_withdrawn(session: AsyncSession, envelope: EventEnvelope) -> None:
        application_id = envelope.correlation.application_id
        if application_id is not None:
            await assessment.withdrawn(session, application_id)
