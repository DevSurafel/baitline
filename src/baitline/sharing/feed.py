"""Public feed: verified, low-risk indicators only.

The allow-list below is the whole policy. Phone numbers, bank accounts, IBANs, e-mail addresses,
handles and names are often stolen or belong to victims, so they have no path into public output.
"""

from __future__ import annotations

import csv
import io
from typing import Any

import stix2
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from baitline.db import IndicatorRow, Report
from baitline.intel.confidence import is_verified
from baitline.intel.taxonomy import benign_domains, label
from baitline.models import IndicatorType, utcnow

PUBLIC_TYPES = frozenset({IndicatorType.DOMAIN, IndicatorType.CRYPTO})
MIN_CRYPTO_CONFIDENCE = 0.9
MIN_PATTERN_COUNT = 3


def is_public(row: IndicatorRow, review_mode: str) -> bool:
    if row.type not in PUBLIC_TYPES or not is_verified(row, review_mode):
        return False
    if row.type == IndicatorType.DOMAIN:
        return row.value not in benign_domains() and row.details.get("legitimate_service") != "yes"
    # Addresses without a checksum could be typos that belong to somebody else.
    return row.confidence >= MIN_CRYPTO_CONFIDENCE and row.details.get("checksum") == "valid"


async def public_indicators(s: AsyncSession, review_mode: str) -> list[IndicatorRow]:
    rows = await s.scalars(
        select(IndicatorRow).where(IndicatorRow.type.in_(PUBLIC_TYPES)).order_by(IndicatorRow.id)
    )
    return [r for r in rows if is_public(r, review_mode)]


async def public_patterns(s: AsyncSession) -> dict[str, Any]:
    """Counts of scam types, impersonated brands and script steps seen at least three times."""
    types: dict[str, int] = {}
    brands: dict[str, int] = {}
    steps: dict[str, int] = {}
    known = _known_brands()
    for r in await s.scalars(select(Report)):
        types[r.scam_type] = types.get(r.scam_type, 0) + 1
        if r.impersonated in known:
            brands[r.impersonated] = brands.get(r.impersonated, 0) + 1
        for step in r.data.get("script_steps", []):
            steps[step] = steps.get(step, 0) + 1

    def keep(d: dict[str, int]) -> dict[str, int]:
        return {k: v for k, v in sorted(d.items(), key=lambda x: -x[1]) if v >= MIN_PATTERN_COUNT}

    return {
        "scam_types": {label(k): v for k, v in keep(types).items()},
        "impersonated_brands": keep(brands),
        "script_steps": keep(steps),
    }


def _known_brands() -> set[str]:
    from baitline.intel.taxonomy import name_patterns

    return {name for name, _ in name_patterns("brands")}


def _entry(r: IndicatorRow) -> dict[str, Any]:
    out = {
        "type": r.type,
        "value": r.value,
        "confidence": r.confidence,
        "status": r.status,
        "first_seen": r.first_seen.isoformat(),
        "last_seen": r.last_seen.isoformat(),
    }
    if r.type == IndicatorType.CRYPTO:
        out["chain"] = r.details.get("chain", "")
    return out


async def feed_json(s: AsyncSession, instance: str, review_mode: str) -> dict[str, Any]:
    rows = await public_indicators(s, review_mode)
    return {
        "feed": "baitline-public",
        "version": 1,
        "instance": instance,
        "generated_at": utcnow().isoformat(),
        "indicators": [_entry(r) for r in rows],
        "patterns": await public_patterns(s),
    }


async def feed_csv(s: AsyncSession, review_mode: str) -> str:
    buf = io.StringIO()
    fields = ["type", "value", "chain", "confidence", "status", "first_seen", "last_seen"]
    w = csv.DictWriter(buf, fields, restval="")
    w.writeheader()
    for r in await public_indicators(s, review_mode):
        w.writerow({k: _csv_safe(v) for k, v in _entry(r).items()})
    return buf.getvalue()


def _csv_safe(v: Any) -> Any:
    """Stop spreadsheet programs from running a value as a formula."""
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v


CURRENCY = {"BTC": "bitcoin", "ETH": "ethereum", "LITECOIN": "litecoin", "TRON": "tron"}


def _pattern(r: IndicatorRow) -> str:
    esc = r.value.replace("\\", "\\\\").replace("'", "\\'")
    if r.type == IndicatorType.DOMAIN:
        return f"[domain-name:value = '{esc}']"
    # STIX 2.1 has no cryptocurrency object, so we use a custom one.
    return f"[x-baitline-crypto-address:value = '{esc}']"


async def feed_stix(s: AsyncSession, instance: str, review_mode: str) -> str:
    who = stix2.Identity(name=instance, identity_class="organization")
    objects: list[Any] = [who]
    for r in await public_indicators(s, review_mode):
        extra: dict[str, Any] = {}
        if r.type == IndicatorType.CRYPTO:
            extra = {"labels": [CURRENCY.get(r.details.get("chain", ""), "cryptocurrency")]}
        objects.append(
            stix2.Indicator(
                name=f"Scam {r.type.replace('_', ' ')}",
                description="Given by a scammer to a Baitline decoy.",
                indicator_types=["malicious-activity"],
                pattern=_pattern(r),
                pattern_type="stix",
                valid_from=r.first_seen,
                confidence=int(r.confidence * 100),
                created_by_ref=who.id,
                **extra,
            )
        )
    return stix2.Bundle(objects=objects).serialize(pretty=True)


async def public_stats(s: AsyncSession, instance: str) -> dict[str, Any]:
    """Real numbers from this instance's database. Simulator runs are never counted."""
    from datetime import timedelta

    from baitline.db import Conversation
    from baitline.models import Channel

    real = (
        select(Report)
        .join(Conversation, Conversation.id == Report.conversation_id)
        .where(
            Conversation.channel != Channel.SIMULATOR,
            Conversation.persona_id != "none",
            (Conversation.flagged.is_(False)) | (Conversation.human_review == "scam"),
        )
    ).subquery()
    n, total = (
        await s.execute(select(func.count(), func.sum(real.c.time_wasted_s)).select_from(real))
    ).one()
    week = await s.execute(
        select(real.c.scam_type, func.count())
        .where(real.c.created_at >= utcnow() - timedelta(days=7))
        .group_by(real.c.scam_type)
        .order_by(func.count().desc())
        .limit(5)
    )
    return {
        "instance": instance,
        "conversations": n,
        "time_wasted_s": round(total or 0),
        "time_note": "Calls count their full length. Text chats count at most 5 minutes per reply.",
        "top_scam_types_7d": [{"type": label(t), "count": c} for t, c in week],
        "generated_at": utcnow().isoformat(),
    }
