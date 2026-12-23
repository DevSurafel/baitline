"""Confidence and verification status of indicators."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from baitline.db import AuditLog, Conversation, IndicatorRow, Sighting
from baitline.models import ReviewStatus


async def rescore(s: AsyncSession, indicator_id: int, *, corroboration_min: int) -> None:
    """Combine independent sightings.

    Sightings from the same counterpart count once. Confidence is 1 - product(1 - c), capped at 0.97
    until a person has approved the indicator. Conversations flagged as a possible real person, or
    marked so by a reviewer, never count.
    """
    row = await s.get(IndicatorRow, indicator_id)
    if row is None:
        return
    rows = (
        await s.execute(
            select(Sighting.confidence, Conversation.counterpart, Conversation.human_review)
            .join(Conversation, Conversation.id == Sighting.conversation_id)
            .where(
                Sighting.indicator_id == indicator_id,
                (Conversation.flagged.is_(False)) | (Conversation.human_review == "scam"),
            )
        )
    ).all()
    best: dict[str, float] = {}
    for conf, who, review in rows:
        if review != "real_person":
            best[who] = max(best.get(who, 0.0), conf)
    miss = 1.0
    for c in best.values():
        miss *= 1 - c
    score = 1 - miss
    if row.screening.get("reported"):
        score = 1 - (1 - score) * 0.5
    row.confidence = round(min(score, 0.97), 3)
    if row.status in (ReviewStatus.UNVERIFIED, ReviewStatus.CORROBORATED):
        row.status = (
            ReviewStatus.CORROBORATED if len(best) >= corroboration_min else ReviewStatus.UNVERIFIED
        )


async def review(
    s: AsyncSession, indicator_id: int, *, approve: bool, reviewer: str, note: str = ""
) -> IndicatorRow:
    row = await s.get(IndicatorRow, indicator_id)
    if row is None:
        raise KeyError(indicator_id)
    row.status = ReviewStatus.APPROVED if approve else ReviewStatus.REJECTED
    row.reviewed_by, row.review_note = reviewer, note
    s.add(
        AuditLog(
            actor=reviewer,
            action="review",
            detail={"indicator": indicator_id, "status": row.status, "note": note},
        )
    )
    return row


def is_verified(row: IndicatorRow, review_mode: str) -> bool:
    """The only definition of "verified". Every export uses it."""
    if row.status == ReviewStatus.APPROVED:
        return True
    return review_mode == "either" and row.status == ReviewStatus.CORROBORATED
