"""Chainabuse (TRM Labs), with the operator's own key. Both directions are off by default.

API reference: https://docs.trmlabs.com/api/chainabuse/reports/get-reports
               https://docs.trmlabs.com/api/chainabuse/reports/contribute-reports
Authentication: HTTP Basic with the API key as both user name and password.
A standard key allows 10 calls a month, so screening results are cached and never automatic.
"""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from baitline.config import Settings
from baitline.db import AuditLog, IndicatorRow, Report, Sighting
from baitline.intel.confidence import is_verified, rescore
from baitline.models import IndicatorType, ScamType, utcnow
from baitline.sharing.feed import is_public

BASE = "https://api.chainabuse.com/v0"
CHAINS = {"BTC", "ETH", "TRON", "SOL", "LITECOIN"}
CATEGORY = {
    ScamType.ROMANCE: "ROMANCE",
    ScamType.INVESTMENT: "PIGBUTCHERING",
    ScamType.SEXTORTION: "SEXTORTION",
    ScamType.TECH_SUPPORT: "IMPERSONATION",
    ScamType.BANK: "IMPERSONATION",
    ScamType.GOVERNMENT: "IMPERSONATION",
    ScamType.DELIVERY: "PHISHING",
}


class ChainabuseError(RuntimeError):
    pass


class Chainabuse:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None):
        if settings.chainabuse_api_key is None:
            raise ChainabuseError("BAITLINE_CHAINABUSE_API_KEY is not set")
        self.settings = settings
        key = settings.chainabuse_api_key.get_secret_value()
        self._auth = httpx.BasicAuth(key, key)
        self._http = client or httpx.AsyncClient(timeout=20)

    async def screen(self, s: AsyncSession, row: IndicatorRow) -> dict[str, Any]:
        if not self.settings.chainabuse_screening:
            raise ChainabuseError("screening is off (BAITLINE_CHAINABUSE_SCREENING)")
        params: dict[str, Any] = {"perPage": 50}
        if row.type == IndicatorType.CRYPTO:
            params["address"] = row.value
        elif row.type == IndicatorType.DOMAIN:
            params["domain"] = row.value
        else:
            raise ChainabuseError("only crypto addresses and domains can be screened")
        r = await self._http.get(f"{BASE}/reports", params=params, auth=self._auth)
        if r.is_error:
            raise ChainabuseError(f"HTTP {r.status_code}")
        data = r.json()
        count = int(data.get("count") or 0)
        row.screening = {
            "source": "chainabuse",
            "reported": count > 0,
            "count": count,
            "checked_by_moderators": any(x.get("checked") for x in data.get("reports") or []),
            "at": utcnow().isoformat(),
        }
        await s.flush()
        await rescore(s, row.id, corroboration_min=self.settings.corroboration_min)
        return row.screening

    async def report(self, s: AsyncSession, row: IndicatorRow, actor: str) -> str:
        """Post one verified, public-safe indicator. Transcripts and quotes are not sent."""
        if not self.settings.chainabuse_reporting:
            raise ChainabuseError("reporting is off (BAITLINE_CHAINABUSE_REPORTING)")
        if not is_verified(row, self.settings.review_mode) or not is_public(
            row, self.settings.review_mode
        ):
            raise ChainabuseError("only verified, publicly shareable indicators can be reported")
        if row.type == IndicatorType.CRYPTO and row.details.get("chain") not in CHAINS:
            raise ChainabuseError("chain not supported by Chainabuse")
        kind = await s.scalar(
            select(Report.scam_type)
            .join(Sighting, Sighting.conversation_id == Report.conversation_id)
            .where(Sighting.indicator_id == row.id)
            .limit(1)
        )
        address = (
            {"domain": row.value}
            if row.type == IndicatorType.DOMAIN
            else {"chain": row.details["chain"], "address": row.value}
        )
        body = [
            {
                "addresses": [address],
                "description": (
                    "A scammer gave this to an automated decoy (Baitline, open source). "
                    f"Scam type: {kind or 'other'}. Reviewed before submission."
                ),
                "scamCategory": CATEGORY.get(ScamType(kind or "other"), "OTHER"),
            }
        ]
        r = await self._http.post(f"{BASE}/reports/batch", json=body, auth=self._auth)
        if r.status_code != 201:
            raise ChainabuseError(f"HTTP {r.status_code}")
        created = r.json().get("createdReports") or []
        if not created:
            raise ChainabuseError("Chainabuse did not accept the report")
        s.add(
            AuditLog(
                actor=actor,
                action="chainabuse_report",
                detail={"indicator": row.id, "report": created[0]["id"]},
            )
        )
        return str(created[0]["id"])
