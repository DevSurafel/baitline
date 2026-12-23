"""Pages that need no login: public stats, public feed, trusted bundles and canary links."""

from __future__ import annotations

import html
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from baitline.db import CanaryHit, CanaryToken
from baitline.sharing import feed, trusted

router = APIRouter()


def _stats_on(request: Request) -> None:
    if not request.app.state.settings.public_stats_enabled:
        raise HTTPException(404)


@router.get("/public/stats.json")
async def stats_json(request: Request) -> dict[str, Any]:
    _stats_on(request)
    async with request.app.state.db.session() as s:
        return await feed.public_stats(s, request.app.state.settings.instance_name)


def _span(seconds: int) -> str:
    h, m = seconds // 3600, seconds % 3600 // 60
    return f"{h} h {m} min" if h else f"{m} min"


@router.get("/public", response_class=HTMLResponse)
async def stats_page(request: Request) -> str:
    st = await stats_json(request)
    e = html.escape
    rows = "".join(
        f"<li><span>{e(t['type'])}</span><b>{t['count']}</b></li>" for t in st["top_scam_types_7d"]
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(st["instance"])}</title>
<style>body{{margin:0;background:#e8edf0;color:#17263a;font:1.1rem/1.5 system-ui,sans-serif}}
main{{max-width:40rem;margin:0 auto;padding:10vh 1.5rem}}h1{{font-size:1.2rem}}
.n{{font-size:clamp(3rem,14vw,6rem);font-weight:800;line-height:1;margin:.3em 0;padding:.15em .2em;
background:#f6c933;display:inline-block}}
ul{{list-style:none;padding:0}}li{{display:flex;justify-content:space-between;border-top:1.5px solid #c2ccd6;padding:.5rem 0}}
small{{color:#506078}}a{{color:#1d5fa8}}</style></head><body><main><h1>{e(st["instance"])}</h1>
<p class="n">{_span(st["time_wasted_s"])}</p><p>of scammers' time spent on AI decoys, across
{st["conversations"]} conversation{"" if st["conversations"] == 1 else "s"}.</p>
<h2>Top scam types this week</h2><ul>{rows or "<li>Nothing yet</li>"}</ul>
<p><small>{e(st["time_note"])} Run with
<a href="https://github.com/DevSurafel/baitline">Baitline</a>.</small></p></main></body></html>"""


@router.get("/public/feed.{fmt}")
async def public_feed(fmt: str, request: Request) -> Response:
    cfg = request.app.state.settings
    if not cfg.public_feed_enabled or fmt not in ("json", "csv", "stix"):
        raise HTTPException(404)
    return await render_feed(request, fmt)


async def render_feed(request: Request, fmt: str) -> Response:
    import json

    cfg = request.app.state.settings
    async with request.app.state.db.session() as s:
        if fmt == "csv":
            return Response(await feed.feed_csv(s, cfg.review_mode), media_type="text/csv")
        if fmt == "stix":
            return Response(
                await feed.feed_stix(s, cfg.instance_name, cfg.review_mode),
                media_type="application/stix+json;version=2.1",
            )
        return Response(
            json.dumps(await feed.feed_json(s, cfg.instance_name, cfg.review_mode)),
            media_type="application/json",
        )


@router.get("/trusted/bundle")
async def trusted_bundle(request: Request) -> dict[str, Any]:
    """For recipients the operator added. Send the token as ``Authorization: Bearer``."""
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    cfg = request.app.state.settings
    async with request.app.state.db.session() as s:
        who = await trusted.recipient_for(s, token) if token else None
        if who is None:
            raise HTTPException(401, "unknown recipient")
        return await trusted.bundle(
            s,
            who,
            instance=cfg.instance_name,
            review_mode=cfg.review_mode,
            key=trusted.load_key(cfg.data_dir),
            actor=f"recipient:{who.name}",
        )


@router.get("/c/{token}", response_class=PlainTextResponse)
async def canary(token: str, request: Request) -> str:
    """Log time, IP address and user agent of a visit. Nothing else, and off by default."""
    if not request.app.state.settings.canary_links_enabled:
        raise HTTPException(404)
    async with request.app.state.db.session() as s:
        if await s.get(CanaryToken, token[:32]) is None:
            raise HTTPException(404)
        s.add(
            CanaryHit(
                token=token[:32],
                ip=(request.client.host if request.client else "")[:64],
                user_agent=request.headers.get("user-agent", "")[:500],
            )
        )
    return "This page is not available."
