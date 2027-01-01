"""Provider webhooks. Every one checks its signature before anything else happens."""

from __future__ import annotations

import json
import logging
import secrets
import time
from typing import Any
from xml.sax.saxutils import quoteattr

import httpx
from fastapi import APIRouter, HTTPException, Request, WebSocket
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy import func, select

from baitline.channels.signatures import meta_ok, telnyx_ok, twilio_ok
from baitline.costs import spent_today
from baitline.db import Conversation
from baitline.engine.conversation import Inbound
from baitline.models import Channel, Status
from baitline.safety.outbound import KillSwitch

router = APIRouter()
log = logging.getLogger("baitline.webhooks")
TOKEN_TTL_S = 120


def _public_url(request: Request) -> str:
    """The address the provider called. Built from settings, not from spoofable headers."""
    base = request.app.state.settings.public_base_url.rstrip("/")
    query = f"?{request.url.query}" if request.url.query else ""
    return f"{base}{request.url.path}{query}"


def _ws_url(app: Any, path: str) -> str:
    base = app.state.settings.public_base_url.rstrip("/")
    return base.replace("https://", "wss://", 1).replace("http://", "ws://", 1) + path


def _issue(app: Any, call: dict[str, str]) -> str:
    now = time.monotonic()
    tokens = app.state.stream_tokens
    for k in [k for k, (_, at) in tokens.items() if now - at > TOKEN_TTL_S]:
        del tokens[k]
    token = secrets.token_urlsafe(24)
    tokens[token] = (call, now)
    return token


def _redeem(app: Any, token: str) -> dict[str, str] | None:
    """Stream tokens work once, for two minutes."""
    call, at = app.state.stream_tokens.pop(token, (None, 0.0))
    return call if call and time.monotonic() - at <= TOKEN_TTL_S else None


async def _can_answer(app: Any) -> bool:
    s = app.state.settings
    if KillSwitch.engaged:
        return False
    async with app.state.db.session() as db:
        active = await db.scalar(
            select(func.count())
            .select_from(Conversation)
            .where(Conversation.status == Status.ACTIVE)
        )
        if (active or 0) >= s.max_concurrent:
            return False
        return not (s.daily_budget_usd > 0 and await spent_today(db) >= s.daily_budget_usd)


# -- Twilio ----------------------------------------------------------------------------------------
async def _twilio_form(request: Request) -> dict[str, str]:
    token = request.app.state.settings.twilio_auth_token
    if token is None:
        raise HTTPException(404)
    form = {k: str(v) for k, v in (await request.form()).items()}
    if not twilio_ok(
        token.get_secret_value(),
        _public_url(request),
        form,
        request.headers.get("x-twilio-signature", ""),
    ):
        raise HTTPException(403, "bad signature")
    return form


def _twiml(body: str) -> Response:
    return Response(
        f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>',
        media_type="application/xml",
    )


@router.post("/webhooks/twilio/sms")
async def twilio_sms(request: Request) -> Response:
    form = await _twilio_form(request)
    adapter = request.app.state.adapters.get("twilio_sms")
    if adapter and form.get("From") and form.get("Body"):
        i = Inbound(
            Channel.SMS,
            "twilio",
            form["From"],
            form["Body"],
            meta={"message_id": form.get("MessageSid", "")},
        )
        if adapter.is_forwarder(form["From"]):
            await adapter.engine.analyse_only(i)
        else:
            await adapter.receive(i)
    return _twiml("")  # the reply goes out later, with a human-like delay


@router.post("/webhooks/twilio/voice")
async def twilio_voice(request: Request) -> Response:
    """https://www.twilio.com/docs/voice/twiml/stream#bidirectional-media-streams"""
    form = await _twilio_form(request)
    if not form.get("CallSid") or not await _can_answer(request.app):
        return _twiml('<Reject reason="busy"/>')
    call = {"call_id": form["CallSid"], "from": form.get("From", "unknown"), "provider": "twilio"}
    token = _issue(request.app, call)
    url = quoteattr(_ws_url(request.app, "/ws/twilio"))
    return _twiml(
        f'<Connect><Stream url={url}><Parameter name="token" value={quoteattr(token)}/>'
        "</Stream></Connect>"
    )


@router.websocket("/ws/twilio")
async def twilio_stream(ws: WebSocket) -> None:
    await ws.accept()
    start = await _wait_for_start(ws)
    info = (start or {}).get("start") or {}
    call = _redeem(ws.app, str((info.get("customParameters") or {}).get("token", "")))
    if call is None or call["provider"] != "twilio" or info.get("callSid") != call["call_id"]:
        await ws.close(code=1008)
        return
    from pipecat.serializers.twilio import TwilioFrameSerializer

    s = ws.app.state.settings
    serializer = TwilioFrameSerializer(
        stream_sid=str(info.get("streamSid") or start.get("streamSid")),  # type: ignore[union-attr]
        call_sid=call["call_id"],
        account_sid=s.twilio_account_sid,
        auth_token=s.twilio_auth_token.get_secret_value() if s.twilio_auth_token else None,
        base_url=ws.app.state.twilio_api_base if hasattr(ws.app.state, "twilio_api_base") else None,
    )
    await _run(ws, serializer, call)


async def _wait_for_start(ws: WebSocket) -> dict[str, Any] | None:
    for _ in range(5):
        try:
            msg = json.loads(await ws.receive_text())
        except Exception:
            return None
        if msg.get("event") == "start":
            return msg
    return None


async def _run(ws: WebSocket, serializer: Any, call: dict[str, str]) -> None:
    from baitline.voice.pipeline import run_call

    engine = ws.app.state.engine
    i = Inbound(Channel.VOICE, call["provider"], call["from"], "", external_id=call["call_id"])
    persona = engine._pick_persona(i)
    i.persona_id = persona.id
    await run_call(engine, ws, serializer, i, persona)


# -- Telnyx ----------------------------------------------------------------------------------------
async def _telnyx_event(request: Request) -> dict[str, Any]:
    s = request.app.state.settings
    if not s.telnyx_public_key:
        raise HTTPException(404)
    body = await request.body()
    if not telnyx_ok(
        s.telnyx_public_key,
        request.headers.get("telnyx-timestamp", ""),
        body,
        request.headers.get("telnyx-signature-ed25519", ""),
    ):
        raise HTTPException(403, "bad signature")
    return json.loads(body).get("data") or {}


@router.post("/webhooks/telnyx/sms")
async def telnyx_sms(request: Request) -> dict[str, bool]:
    data = await _telnyx_event(request)
    adapter = request.app.state.adapters.get("telnyx_sms")
    p = data.get("payload") or {}
    if data.get("event_type") == "message.received" and p.get("direction") == "inbound" and adapter:
        sender, text = (p.get("from") or {}).get("phone_number"), p.get("text")
        if sender and text:
            i = Inbound(Channel.SMS, "telnyx", sender, text, meta={"message_id": p.get("id", "")})
            if adapter.is_forwarder(sender):
                await adapter.engine.analyse_only(i)
            else:
                await adapter.receive(i)
    return {"ok": True}


async def _telnyx_command(request: Request, call_id: str, action: str, body: dict) -> None:
    s = request.app.state.settings
    client = getattr(request.app.state, "http", None) or httpx.AsyncClient(timeout=10)
    r = await client.post(
        f"https://api.telnyx.com/v2/calls/{call_id}/actions/{action}",
        json=body,
        headers={"Authorization": f"Bearer {s.telnyx_api_key.get_secret_value()}"},
    )
    if r.is_error:
        log.error("Telnyx %s failed: HTTP %s", action, r.status_code)


@router.post("/webhooks/telnyx/voice")
async def telnyx_voice(request: Request) -> dict[str, bool]:
    """https://developers.telnyx.com/docs/voice/programmable-voice/media-streaming"""
    data = await _telnyx_event(request)
    p = data.get("payload") or {}
    if data.get("event_type") != "call.initiated" or p.get("direction") != "incoming":
        return {"ok": True}
    if request.app.state.settings.telnyx_api_key is None:
        raise HTTPException(404)
    call_id = str(p["call_control_id"])
    if not await _can_answer(request.app):
        await _telnyx_command(request, call_id, "reject", {"cause": "USER_BUSY"})
        return {"ok": True}
    token = _issue(
        request.app, {"call_id": call_id, "from": p.get("from", "unknown"), "provider": "telnyx"}
    )
    await _telnyx_command(
        request,
        call_id,
        "answer",
        {
            "stream_url": _ws_url(request.app, f"/ws/telnyx?token={token}"),
            "stream_track": "inbound_track",
            "stream_bidirectional_mode": "rtp",
            "stream_bidirectional_codec": "PCMU",
        },
    )
    return {"ok": True}


@router.websocket("/ws/telnyx")
async def telnyx_stream(ws: WebSocket) -> None:
    await ws.accept()
    call = _redeem(ws.app, ws.query_params.get("token", ""))
    start = await _wait_for_start(ws) if call else None
    info = (start or {}).get("start") or {}
    if call is None or start is None or info.get("call_control_id") != call["call_id"]:
        await ws.close(code=1008)
        return
    from pipecat.serializers.telnyx import TelnyxFrameSerializer

    s = ws.app.state.settings
    encoding = (info.get("media_format") or {}).get("encoding", "PCMU")
    serializer = TelnyxFrameSerializer(
        stream_id=str(start.get("stream_id")),
        outbound_encoding=encoding,
        inbound_encoding="PCMU",
        call_control_id=call["call_id"],
        api_key=s.telnyx_api_key.get_secret_value() if s.telnyx_api_key else None,
    )
    await _run(ws, serializer, call)


# -- WhatsApp --------------------------------------------------------------------------------------
@router.get("/webhooks/whatsapp")
async def whatsapp_verify(request: Request) -> PlainTextResponse:
    want = request.app.state.settings.whatsapp_verify_token
    q = request.query_params
    if (
        want is None
        or q.get("hub.mode") != "subscribe"
        or not secrets.compare_digest(q.get("hub.verify_token", ""), want.get_secret_value())
    ):
        raise HTTPException(403)
    return PlainTextResponse(q.get("hub.challenge", ""))


@router.post("/webhooks/whatsapp")
async def whatsapp(request: Request) -> dict[str, bool]:
    adapter = request.app.state.adapters.get("whatsapp")
    secret = request.app.state.settings.whatsapp_app_secret
    if adapter is None or secret is None:
        raise HTTPException(404)
    body = await request.body()
    if not meta_ok(secret.get_secret_value(), body, request.headers.get("x-hub-signature-256", "")):
        raise HTTPException(403, "bad signature")
    for entry in json.loads(body).get("entry") or []:
        for change in entry.get("changes") or []:
            for m in (change.get("value") or {}).get("messages") or []:
                # People with a WhatsApp username can arrive without a phone number.
                # https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids/
                sender = m.get("from") or m.get("from_user_id")
                if m.get("type") != "text" or not sender:
                    continue
                i = Inbound(
                    Channel.WHATSAPP,
                    "whatsapp",
                    str(sender),
                    m["text"]["body"],
                    meta={"message_id": m.get("id", "")},
                )
                if adapter.is_forwarder(i.counterpart):
                    await adapter.engine.analyse_only(i)
                else:
                    await adapter.receive(i)
    return {"ok": True}
