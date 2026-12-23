"""Operator API used by the dashboard. Every route needs the admin token."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from baitline.api.public import render_feed
from baitline.costs import spent_today
from baitline.db import (
    AuditLog,
    CanaryHit,
    CanaryToken,
    Clip,
    Conversation,
    CostEntry,
    IndicatorRow,
    Recipient,
    Report,
    Sighting,
    Turn,
)
from baitline.engine.conversation import Inbound
from baitline.highlights import moments, render
from baitline.intel.cluster import campaigns
from baitline.intel.confidence import rescore, review
from baitline.intel.report import lines_of
from baitline.models import Channel, ReviewStatus, Role, ScamReport
from baitline.persona import Persona, load_personas, save_persona
from baitline.policy import PROVIDER_RULES, jurisdiction_info, may_stay_in_character
from baitline.safety.outbound import KillSwitch
from baitline.sharing import templates, trusted
from baitline.sharing.chainabuse import Chainabuse, ChainabuseError
from baitline.sharing.feed import is_public, public_stats

router = APIRouter()
ACTOR = "operator"


def _conv(c: Conversation, report: Report | None, turns: int) -> dict[str, Any]:
    return {
        "id": c.id,
        "channel": c.channel,
        "provider": c.provider,
        "counterpart": c.counterpart,
        "persona": c.persona_id,
        "state": c.state,
        "status": c.status,
        "end_reason": c.end_reason,
        "in_character": c.in_character,
        "flagged": c.flagged,
        "flag_reason": c.flag_reason,
        "human_review": c.human_review,
        "has_audio": bool(c.recording_path),
        "started_at": c.started_at,
        "last_at": c.last_at,
        "turns": turns,
        "scam_type": report.scam_type if report else None,
        "impersonated": report.impersonated if report else None,
        "time_wasted_s": report.time_wasted_s if report else 0,
    }


@router.get("/overview")
async def overview(request: Request) -> dict[str, Any]:
    cfg = request.app.state.settings
    async with request.app.state.db.session() as s:
        active = await s.scalar(
            select(func.count()).select_from(Conversation).where(Conversation.status == "active")
        )
        flagged = await s.scalar(
            select(func.count())
            .select_from(Conversation)
            .where(Conversation.flagged, Conversation.human_review.is_(None))
        )
        queue = await s.scalar(
            select(func.count())
            .select_from(IndicatorRow)
            .where(IndicatorRow.status.in_(["unverified", "corroborated"]))
        )
        costs = (
            await s.execute(
                select(
                    CostEntry.provider,
                    CostEntry.kind,
                    func.sum(CostEntry.units),
                    func.sum(CostEntry.usd),
                ).group_by(CostEntry.provider, CostEntry.kind)
            )
        ).all()
        return {
            "kill_switch": KillSwitch.engaged,
            "active": active,
            "flagged": flagged,
            "review_queue": queue,
            "spent_today_usd": round(await spent_today(s), 4),
            "daily_budget_usd": cfg.daily_budget_usd,
            "costs": [
                {"provider": p, "kind": k, "units": round(u, 2), "usd": round(c, 4)}
                for p, k, u, c in costs
            ],
            "stats": await public_stats(s, cfg.instance_name),
        }


@router.get("/conversations")
async def conversations(
    request: Request, status: str | None = None, flagged: bool | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    counts = (
        select(Turn.conversation_id, func.count().label("n"))
        .group_by(Turn.conversation_id)
        .subquery()
    )
    q = (
        select(Conversation, Report, counts.c.n)
        .outerjoin(Report, Report.conversation_id == Conversation.id)
        .outerjoin(counts, counts.c.conversation_id == Conversation.id)
        .order_by(Conversation.last_at.desc())
        .limit(min(limit, 500))
    )
    if status:
        q = q.where(Conversation.status == status)
    if flagged is not None:
        q = q.where(Conversation.flagged.is_(flagged))
    async with request.app.state.db.session() as s:
        rows = (await s.execute(q)).all()
        tapes: dict[str, list[str]] = {c.id: [] for c, _, _ in rows}
        for ident, state in await s.execute(
            select(Turn.conversation_id, Turn.state)
            .where(Turn.conversation_id.in_(tapes), Turn.role == Role.PERSONA)
            .order_by(Turn.conversation_id, Turn.idx)
        ):
            tapes[ident].append(state)
        return [{**_conv(c, r, n or 0), "tape": tapes[c.id]} for c, r, n in rows]


async def _load(request: Request, ident: str) -> tuple[Conversation, list[Turn], Report | None]:
    async with request.app.state.db.session() as s:
        c = await s.get(Conversation, ident)
        if c is None:
            raise HTTPException(404)
        turns = list(
            await s.scalars(select(Turn).where(Turn.conversation_id == ident).order_by(Turn.idx))
        )
        return c, turns, await s.get(Report, ident)


@router.get("/conversations/{ident}")
async def conversation(ident: str, request: Request) -> dict[str, Any]:
    c, turns, rep = await _load(request, ident)
    return {
        **_conv(c, rep, len(turns)),
        "transcript": [
            {
                "idx": t.idx,
                "role": t.role,
                "text": t.text,
                "state": t.state,
                "tactic": t.tactic,
                "at": t.at,
                "source": t.meta.get("source"),
                "rejected": t.meta.get("rejected", []),
                "interrupted": t.meta.get("interrupted", False),
            }
            for t in turns
        ],
        "report": rep.data if rep else None,
        "moments": [m.__dict__ for m in moments.find_moments(turns)],
    }


@router.post("/conversations/{ident}/end")
async def end_conversation(ident: str, request: Request) -> dict[str, bool]:
    return {"ended": await request.app.state.engine.end(ident, "operator")}


class Verdict(BaseModel):
    verdict: Literal["scam", "real_person"]


@router.post("/conversations/{ident}/review")
async def review_conversation(ident: str, body: Verdict, request: Request) -> dict[str, str]:
    """A person decides whether this was a scammer. "real_person" removes it from all counts."""
    cfg = request.app.state.settings
    async with request.app.state.db.session() as s:
        c = await s.get(Conversation, ident)
        if c is None:
            raise HTTPException(404)
        c.human_review = body.verdict
        c.flagged = c.flagged or body.verdict == "real_person"
        s.add(
            AuditLog(
                actor=ACTOR,
                action="conversation_review",
                detail={"conversation": ident, "verdict": body.verdict},
            )
        )
        await s.flush()
        for i in await s.scalars(
            select(Sighting.indicator_id).where(Sighting.conversation_id == ident)
        ):
            await rescore(s, i, corroboration_min=cfg.corroboration_min)
    return {"verdict": body.verdict}


@router.delete("/conversations/{ident}")
async def delete_conversation(ident: str, request: Request) -> dict[str, bool]:
    """Erase a conversation, its recording and its clips (for example after a real person asks)."""
    async with request.app.state.db.session() as s:
        c = await s.get(Conversation, ident)
        if c is None:
            raise HTTPException(404)
        paths = [
            c.recording_path,
            *await s.scalars(select(Clip.path).where(Clip.conversation_id == ident)),
        ]
        touched = list(
            await s.scalars(select(Sighting.indicator_id).where(Sighting.conversation_id == ident))
        )
        await s.delete(c)
        await s.flush()
        for i in touched:
            left = await s.scalar(select(func.count()).where(Sighting.indicator_id == i))
            row = await s.get(IndicatorRow, i)
            if row is not None and not left:
                await s.delete(row)
            elif row is not None:
                await rescore(s, i, corroboration_min=request.app.state.settings.corroboration_min)
        s.add(AuditLog(actor=ACTOR, action="conversation_deleted", detail={"conversation": ident}))
    for p in paths:
        if p:
            Path(p).unlink(missing_ok=True)
    return {"deleted": True}


@router.get("/conversations/{ident}/template/{body_id}", response_class=PlainTextResponse)
async def template(ident: str, body_id: str, request: Request) -> str:
    _, _, rep = await _load(request, ident)
    if rep is None or body_id not in templates.BODIES:
        raise HTTPException(404)
    return templates.render(body_id, ScamReport.model_validate(rep.data))


@router.get("/reporting-bodies")
async def bodies() -> list[dict[str, str]]:
    return [{"id": k, **b.__dict__} for k, b in templates.BODIES.items()]


class Switch(BaseModel):
    on: bool


@router.post("/kill-switch")
async def kill_switch(body: Switch, request: Request) -> dict[str, Any]:
    ended = await request.app.state.engine.kill_all(body.on, ACTOR)
    return {"kill_switch": body.on, "ended": ended}


# -- indicators and campaigns ----------------------------------------------------------------------
@router.get("/indicators")
async def indicators(request: Request, status: str | None = None, limit: int = 200) -> list[dict]:
    cfg = request.app.state.settings
    n = (
        select(Sighting.indicator_id, func.count().label("n"))
        .group_by(Sighting.indicator_id)
        .subquery()
    )
    q = (
        select(IndicatorRow, n.c.n)
        .outerjoin(n, n.c.indicator_id == IndicatorRow.id)
        .order_by(IndicatorRow.confidence.desc(), IndicatorRow.id)
        .limit(min(limit, 1000))
    )
    if status == "queue":
        q = q.where(IndicatorRow.status.in_(["unverified", "corroborated"]))
    elif status:
        q = q.where(IndicatorRow.status == status)
    async with request.app.state.db.session() as s:
        out = []
        for r, count in (await s.execute(q)).all():
            seen = (
                await s.scalars(select(Sighting).where(Sighting.indicator_id == r.id).limit(3))
            ).all()
            out.append(
                {
                    "id": r.id,
                    "type": r.type,
                    "value": r.value,
                    "details": r.details,
                    "confidence": r.confidence,
                    "status": r.status,
                    "sightings": count or 0,
                    "public": is_public(r, cfg.review_mode),
                    "screening": r.screening,
                    "first_seen": r.first_seen,
                    "last_seen": r.last_seen,
                    "evidence": [
                        {"conversation": x.conversation_id, "turn": x.turn_idx, "quote": x.quote}
                        for x in seen
                    ],
                }
            )
        return out


class ReviewBody(BaseModel):
    approve: bool
    reviewer: str = Field("operator", max_length=120)
    note: str = Field("", max_length=2000)


@router.post("/indicators/{ident}/review")
async def review_indicator(ident: int, body: ReviewBody, request: Request) -> dict[str, str]:
    async with request.app.state.db.session() as s:
        try:
            row = await review(
                s, ident, approve=body.approve, reviewer=body.reviewer, note=body.note
            )
        except KeyError:
            raise HTTPException(404) from None
        return {"status": ReviewStatus(row.status).value}


@router.post("/indicators/{ident}/{action}")
async def chainabuse(
    ident: int, action: Literal["screen", "report"], request: Request
) -> dict[str, Any]:
    async with request.app.state.db.session() as s:
        row = await s.get(IndicatorRow, ident)
        if row is None:
            raise HTTPException(404)
        try:
            client = Chainabuse(
                request.app.state.settings, getattr(request.app.state, "http", None)
            )
            if action == "screen":
                return await client.screen(s, row)
            return {"report_id": await client.report(s, row, ACTOR)}
        except ChainabuseError as e:
            raise HTTPException(400, str(e)) from None


@router.get("/campaigns")
async def list_campaigns(request: Request) -> list[dict]:
    cfg = request.app.state.settings
    async with request.app.state.db.session() as s:
        return await campaigns(s, backend=cfg.embeddings, model=cfg.embedding_model)


# -- exports ---------------------------------------------------------------------------------------
@router.get("/export/feed.{fmt}")
async def preview_feed(fmt: Literal["json", "csv", "stix"], request: Request) -> Response:
    """The same content as the public feed, even while the public feed is off."""
    async with request.app.state.db.session() as s:
        s.add(AuditLog(actor=ACTOR, action="feed_export", detail={"format": fmt}))
    return await render_feed(request, fmt)


class RecipientBody(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    kind: Literal["bank", "telco", "law_enforcement", "platform", "researcher"]
    contact: str = Field(min_length=3, max_length=320)


@router.get("/recipients")
async def recipients(request: Request) -> dict[str, Any]:
    async with request.app.state.db.session() as s:
        rows = await s.scalars(select(Recipient).order_by(Recipient.created_at))
        return {
            "public_key": trusted.public_key_b64(
                trusted.load_key(request.app.state.settings.data_dir)
            ),
            "recipients": [
                {
                    "id": r.id,
                    "name": r.name,
                    "kind": r.kind,
                    "contact": r.contact,
                    "active": r.active,
                }
                for r in rows
            ],
        }


@router.post("/recipients")
async def add_recipient(body: RecipientBody, request: Request) -> dict[str, str]:
    async with request.app.state.db.session() as s:
        r, token = await trusted.add_recipient(s, **body.model_dump(), actor=ACTOR)
        return {"id": r.id, "token": token}


@router.delete("/recipients/{ident}")
async def disable_recipient(ident: str, request: Request) -> dict[str, bool]:
    async with request.app.state.db.session() as s:
        r = await s.get(Recipient, ident)
        if r is None:
            raise HTTPException(404)
        r.active = False
        s.add(AuditLog(actor=ACTOR, action="recipient_disabled", detail={"id": ident}))
    return {"active": False}


@router.post("/recipients/{ident}/bundle")
async def export_bundle(
    ident: str, request: Request, include_unverified: bool = False
) -> dict[str, Any]:
    cfg = request.app.state.settings
    async with request.app.state.db.session() as s:
        r = await s.get(Recipient, ident)
        if r is None or not r.active:
            raise HTTPException(404)
        return await trusted.bundle(
            s,
            r,
            instance=cfg.instance_name,
            review_mode=cfg.review_mode,
            key=trusted.load_key(cfg.data_dir),
            actor=ACTOR,
            include_unverified=include_unverified,
        )


@router.get("/audit")
async def audit(request: Request, limit: int = 200) -> list[dict[str, Any]]:
    async with request.app.state.db.session() as s:
        rows = await s.scalars(
            select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000))
        )
        return [
            {"at": r.at, "actor": r.actor, "action": r.action, "detail": r.detail} for r in rows
        ]


@router.get("/canary-hits")
async def canary_hits(request: Request) -> list[dict[str, Any]]:
    async with request.app.state.db.session() as s:
        rows = await s.execute(
            select(CanaryHit, CanaryToken.conversation_id)
            .join(CanaryToken, CanaryToken.token == CanaryHit.token)
            .order_by(CanaryHit.id.desc())
            .limit(200)
        )
        return [
            {"at": h.at, "ip": h.ip, "user_agent": h.user_agent, "conversation": c} for h, c in rows
        ]


# -- personas --------------------------------------------------------------------------------------
@router.get("/personas")
async def personas(request: Request) -> list[dict[str, Any]]:
    return [p.model_dump(mode="json") for p in request.app.state.engine.personas.values()]


@router.put("/personas/{ident}")
async def put_persona(ident: str, body: Persona, request: Request) -> dict[str, bool]:
    if ident != body.id:
        raise HTTPException(422, "the id in the address and in the persona must match")
    eng = request.app.state.engine
    folder = eng.settings.personas_path
    try:
        await asyncio.to_thread(save_persona, folder, body)
        eng.personas = await asyncio.to_thread(load_personas, folder)
    except OSError:
        raise HTTPException(409, "the personas folder is read-only") from None
    return {"saved": True}


# -- clips -----------------------------------------------------------------------------------------
class ClipBody(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    kind: Literal["png", "mp4"] = "png"
    keep_caller_pitch: bool = False


@router.post("/conversations/{ident}/clips")
async def make_clip(ident: str, body: ClipBody, request: Request) -> dict[str, Any]:
    cfg, eng = request.app.state.settings, request.app.state.engine
    c, turns, rep = await _load(request, ident)
    try:
        render.check_allowed(c, cfg, audio=body.kind == "mp4")
        values = [i["value"] for i in (rep.data.get("indicators") if rep else None) or []]
        values = [
            v
            for v, i in zip(values, (rep.data["indicators"] if rep else []), strict=True)
            if i["type"] not in ("app", "gift_card", "payment_app")
        ]
        lines = render.prepare(
            turns,
            body.start,
            body.end,
            [*values, c.counterpart],
            wallet=eng.wallet(c),
            protected=cfg.protected_strings,
        )
        clip = Clip(
            conversation_id=ident, kind=body.kind, start_turn=body.start, end_turn=body.end, path=""
        )
        from baitline.db import new_id

        clip.id = new_id()
        path = cfg.data_dir / "clips" / f"{clip.id}.{body.kind}"
        sim = render.is_simulated(c)
        if body.kind == "png":
            name = eng.personas[c.persona_id].name if c.persona_id in eng.personas else "Decoy"
            await asyncio.to_thread(
                render.chat_png, lines, path, title=f"{name} vs. a scammer", simulated=sim
            )
        else:
            if not c.recording_path or not Path(c.recording_path).exists():
                raise render.ClipRefused("this conversation has no recording")
            await asyncio.to_thread(
                render.call_mp4,
                Path(c.recording_path),
                lines,
                path,
                pitch=1.0 if body.keep_caller_pitch else 0.82,
                simulated=sim,
            )
    except render.ClipRefused as e:
        raise HTTPException(409, str(e)) from None
    clip.path = str(path)
    async with request.app.state.db.session() as s:
        s.add(clip)
        s.add(
            AuditLog(
                actor=ACTOR, action="clip_made", detail={"clip": clip.id, "conversation": ident}
            )
        )
    return {"id": clip.id, "kind": clip.kind}


@router.get("/clips")
async def clips(request: Request) -> list[dict[str, Any]]:
    async with request.app.state.db.session() as s:
        rows = await s.scalars(select(Clip).order_by(Clip.created_at.desc()).limit(200))
        return [
            {
                "id": c.id,
                "kind": c.kind,
                "conversation": c.conversation_id,
                "created_at": c.created_at,
            }
            for c in rows
        ]


@router.get("/clips/{ident}/file")
async def clip_file(ident: str, request: Request) -> FileResponse:
    async with request.app.state.db.session() as s:
        c = await s.get(Clip, ident)
    if c is None or not Path(c.path).exists():
        raise HTTPException(404)
    return FileResponse(c.path, filename=f"baitline-{c.id[:8]}.{c.kind}")


# -- settings and simulator ------------------------------------------------------------------------
@router.get("/settings")
async def settings(request: Request) -> dict[str, Any]:
    """Read-only view without secrets. Settings change through environment variables."""
    cfg = request.app.state.settings
    j = jurisdiction_info(cfg.jurisdiction)
    return {
        "instance_name": cfg.instance_name,
        "jurisdiction": j.__dict__,
        "legal_checklist_confirmed": cfg.legal_checklist_confirmed,
        "store_audio": cfg.store_audio,
        "recording_notice": cfg.recording_notice,
        "llm": {"provider": cfg.llm_provider, "model": cfg.llm_model},
        "voice": {
            "stt": cfg.stt_provider,
            "tts": cfg.tts_provider,
            "background": cfg.background_sound,
        },
        "limits": {
            "max_messages": cfg.max_messages,
            "max_duration_s": cfg.max_duration_s,
            "max_concurrent": cfg.max_concurrent,
            "daily_budget_usd": cfg.daily_budget_usd,
        },
        "review_mode": cfg.review_mode,
        "corroboration_min": cfg.corroboration_min,
        "public_feed": cfg.public_feed_enabled,
        "public_stats": cfg.public_stats_enabled,
        "canary_links": cfg.canary_links_enabled,
        "chainabuse": {
            "screening": cfg.chainabuse_screening,
            "reporting": cfg.chainabuse_reporting,
        },
        "channels": [
            {
                "provider": p,
                "in_character": may_stay_in_character(p, cfg),
                "reason": rule.reason,
                "url": rule.url,
                "permission": bool(cfg.provider_permissions.get(p)),
            }
            for p, rule in PROVIDER_RULES.items()
        ],
        "channels_on": list(request.app.state.adapters),
    }


class SimBody(BaseModel):
    session: str = Field(min_length=4, max_length=64)
    text: str = Field(min_length=1, max_length=4000)
    persona: str | None = None


@router.post("/simulator")
async def simulator(body: SimBody, request: Request) -> dict[str, Any]:
    """Play the scammer yourself. Nothing leaves this server."""
    r = await request.app.state.engine.handle(
        Inbound(
            Channel.SIMULATOR,
            "simulator",
            "dashboard",
            body.text,
            external_id=body.session,
            persona_id=body.persona,
        )
    )
    if r is None:
        return {"reply": None}
    return {"reply": r.text, "conversation": r.conversation_id, "state": r.state, "ends": r.ends}


__all__ = ["router", "Role", "lines_of"]
