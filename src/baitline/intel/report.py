"""Build a Scam Report from a conversation and store its indicators."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from baitline.canary import Wallet
from baitline.db import Conversation, IndicatorRow, Report, Sighting, Turn
from baitline.intel.confidence import rescore
from baitline.intel.extract import Line, extract_rules, impersonated
from baitline.intel.taxonomy import classify, script_steps
from baitline.models import Channel, Indicator, Role, ScamReport

TEXT_GAP_CAP_S = 300.0


def lines_of(turns: Sequence[Turn]) -> list[Line]:
    return [(t.idx, t.role, t.text) for t in turns]


def time_wasted(conv: Conversation, turns: Sequence[Turn]) -> tuple[float, str]:
    """Voice: the call's length. Text: an estimate that never counts more than 5 minutes per reply."""
    if conv.channel == Channel.VOICE:
        end = conv.ended_at or conv.last_at
        return max(0.0, (end - conv.started_at).total_seconds()), "call_duration"
    total = 0.0
    for prev, cur in zip(turns, turns[1:], strict=False):
        if prev.role == Role.PERSONA and cur.role == Role.SCAMMER:
            total += min(TEXT_GAP_CAP_S, max(0.0, (cur.at - prev.at).total_seconds()))
    return total, "text_estimate_capped_300s_per_reply"


def build_report(
    conv: Conversation,
    turns: Sequence[Turn],
    *,
    region: str,
    wallet: Wallet | None,
    extra: Sequence[Indicator] = (),
) -> ScamReport:
    lines = lines_of(turns)
    scammer = [t for _, r, t in lines if r == Role.SCAMMER]
    indicators = extract_rules(lines, region=region, wallet=wallet)
    have = {(i.type, i.value.lower()) for i in indicators}
    indicators += [i for i in extra if (i.type, i.value.lower()) not in have]
    kind, kind_conf = classify(scammer)
    wasted, method = time_wasted(conv, turns)
    end = conv.ended_at or conv.last_at
    return ScamReport(
        conversation_id=conv.id,
        channel=Channel(conv.channel),
        started_at=conv.started_at,
        ended_at=conv.ended_at,
        duration_s=round(max(0.0, (end - conv.started_at).total_seconds()), 1),
        language=conv.language,
        scam_type=kind,
        scam_type_confidence=kind_conf,
        impersonated=impersonated(lines),
        indicators=indicators,
        script_steps=script_steps(scammer),
        time_wasted_s=round(wasted, 1),
        time_wasted_method=method,
        persona_id=conv.persona_id,
        flagged_for_review=conv.flagged,
        flag_reason=conv.flag_reason,
    )


async def store_report(s: AsyncSession, report: ScamReport, *, corroboration_min: int) -> None:
    """Save the report, replacing any earlier version for this conversation."""
    row = await s.get(Report, report.conversation_id)
    if row is None:
        row = Report(conversation_id=report.conversation_id, scam_type="other")
        s.add(row)
    row.scam_type = report.scam_type
    row.impersonated = report.impersonated
    row.time_wasted_s = report.time_wasted_s
    row.data = report.model_dump(mode="json")

    old = set(
        await s.scalars(
            select(Sighting.indicator_id).where(Sighting.conversation_id == report.conversation_id)
        )
    )
    await s.execute(delete(Sighting).where(Sighting.conversation_id == report.conversation_id))
    touched: set[int] = set(old)
    seen: set[int] = set()
    for ind in report.indicators:
        rec = await s.scalar(
            select(IndicatorRow).where(
                IndicatorRow.type == ind.type, IndicatorRow.value == ind.value[:500]
            )
        )
        if rec is None:
            rec = IndicatorRow(
                type=ind.type, value=ind.value[:500], details=dict(ind.details), screening={}
            )
            s.add(rec)
        rec.last_seen = report.ended_at or report.started_at
        await s.flush()
        if rec.id in seen:
            continue
        seen.add(rec.id)
        touched.add(rec.id)
        s.add(
            Sighting(
                indicator_id=rec.id,
                conversation_id=report.conversation_id,
                turn_idx=ind.evidence.turn,
                quote=ind.evidence.quote,
                confidence=ind.confidence,
                extractor=ind.extractor,
            )
        )
    await s.flush()
    for ident in touched:
        await rescore(s, ident, corroboration_min=corroboration_min)
