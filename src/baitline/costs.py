"""Cost tracking and the daily budget."""

from __future__ import annotations

from datetime import datetime, time

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from baitline.db import CostEntry
from baitline.models import utcnow


async def add_cost(
    s: AsyncSession, conversation_id: str | None, provider: str, kind: str, units: float, usd: float
) -> None:
    s.add(
        CostEntry(
            conversation_id=conversation_id, provider=provider, kind=kind, units=units, usd=usd
        )
    )


def _today() -> datetime:
    now = utcnow()
    return datetime.combine(now.date(), time.min, tzinfo=now.tzinfo)


async def spent_today(s: AsyncSession) -> float:
    total = await s.scalar(select(func.sum(CostEntry.usd)).where(CostEntry.at >= _today()))
    return float(total or 0.0)
