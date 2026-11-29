"""In-app notifications, created from the events A receives from B and C.

Ported from the Java ``NotificationService``. ``add`` writes into the caller's session without
committing (it runs inside an event handler's transaction); the read APIs commit their own work.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core.ids import next_id
from lendflow.domains.customer.schemas import NotificationItem
from lendflow.models.notification import Notification


async def add(
    session: AsyncSession, customer_id: str, title: str, body: str, link: str | None
) -> None:
    session.add(
        Notification(
            id=await next_id(session, "NTF"),
            customer_id=customer_id,
            created_at=datetime.now(UTC),
            title=title,
            body=body[:500],
            link=link,
        )
    )


async def list_for(session: AsyncSession, customer_id: str) -> list[NotificationItem]:
    rows = (
        await session.exec(
            select(Notification)
            .where(Notification.customer_id == customer_id)
            .order_by(col(Notification.created_at).desc())
        )
    ).all()
    return [
        NotificationItem(
            id=n.id,
            at=n.created_at.isoformat(),
            title=n.title,
            body=n.body,
            read=n.read,
            link=n.link,
        )
        for n in rows
    ]


async def unread_count(session: AsyncSession, customer_id: str) -> int:
    result = await session.exec(
        select(func.count())
        .select_from(Notification)
        .where(Notification.customer_id == customer_id)
        .where(col(Notification.read).is_(False))
    )
    return int(result.one())


async def mark_all_read(session: AsyncSession, customer_id: str) -> None:
    rows = (
        await session.exec(select(Notification).where(Notification.customer_id == customer_id))
    ).all()
    for n in rows:
        n.read = True
        session.add(n)
    await session.commit()
