"""HTTP application: webhooks, operator API, public pages and the trusted channel."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from baitline import __version__
from baitline.channels.base import ChannelAdapter
from baitline.config import REPO_DIR, Settings, get_settings
from baitline.db import Database
from baitline.engine.conversation import Engine
from baitline.safety.outbound import KillSwitch

log = logging.getLogger("baitline.api")


def require_admin(request: Request) -> str:
    """Operator routes need ``Authorization: Bearer <BAITLINE_ADMIN_TOKEN>``."""
    token = request.app.state.settings.admin_token
    if token is None or len(token.get_secret_value()) < 16:
        raise HTTPException(503, "Set BAITLINE_ADMIN_TOKEN (at least 16 characters) first")
    given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), token.get_secret_value().encode()):
        raise HTTPException(401, "Bad token", headers={"WWW-Authenticate": "Bearer"})
    return "operator"


Admin = Depends(require_admin)


def build_adapters(engine: Engine) -> dict[str, ChannelAdapter]:
    """Switch on every channel that has its credentials."""
    from baitline.channels.email import EmailAdapter
    from baitline.channels.messaging import TelnyxSMS, TwilioSMS, WhatsAppAdapter
    from baitline.channels.telegram import TelegramAdapter

    s = engine.settings
    out: dict[str, ChannelAdapter] = {}
    if s.telegram_bot_token:
        out["telegram"] = TelegramAdapter(engine)
    if s.imap_host and s.smtp_host and s.email_user and s.email_password:
        out["email"] = EmailAdapter(engine)
    if s.twilio_account_sid and s.twilio_auth_token and s.twilio_number:
        out["twilio_sms"] = TwilioSMS(engine)
    if s.telnyx_api_key and s.telnyx_public_key and s.telnyx_number:
        out["telnyx_sms"] = TelnyxSMS(engine)
    if s.whatsapp_token and s.whatsapp_phone_number_id and s.whatsapp_app_secret:
        out["whatsapp"] = WhatsAppAdapter(engine)
    return out


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    cfg = settings or get_settings()
    db = engine.db if engine else Database(cfg.database_url)
    eng = engine or Engine(cfg, db)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await db.create()
        async with db.session() as s:
            await KillSwitch.load(s)
        app.state.adapters.update(build_adapters(eng))
        for a in app.state.adapters.values():
            await a.start()

        async def sweeper() -> None:
            while True:
                await asyncio.sleep(3600)
                with contextlib.suppress(Exception):
                    await eng.sweep()

        async def switch_watch() -> None:
            # Lets `baitline kill` and other processes stop this server too.
            while True:
                await asyncio.sleep(1)
                with contextlib.suppress(Exception):
                    async with db.session() as s:
                        await KillSwitch.load(s)

        jobs = [asyncio.create_task(sweeper()), asyncio.create_task(switch_watch())]
        log.info("channels on: %s", ", ".join(app.state.adapters) or "none (simulator only)")
        yield
        for j in jobs:
            j.cancel()
        for a in app.state.adapters.values():
            await a.stop()
        await db.close()

    app = FastAPI(title="Baitline", version=__version__, lifespan=lifespan, docs_url="/api/docs")
    app.state.settings, app.state.engine, app.state.db = cfg, eng, db
    app.state.adapters, app.state.stream_tokens = {}, {}

    from baitline.api import admin, public, webhooks

    app.include_router(admin.router, prefix="/api", dependencies=[Admin])
    app.include_router(public.router)
    app.include_router(webhooks.router)

    @app.middleware("http")
    async def _headers(request: Request, call_next: Any) -> Response:
        r = await call_next(request)
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("X-Frame-Options", "DENY")
        r.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith("/api/docs"):
            r.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; "
                "style-src 'self' 'unsafe-inline'",
            )
        return r

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    dist = next(
        (p for p in (REPO_DIR / "dashboard" / "dist", Path("/app/dashboard")) if p.is_dir()), None
    )
    if dist:
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str) -> FileResponse:
            if path.startswith(("api/", "webhooks/", "ws/", "trusted/", "public")):
                raise HTTPException(404)
            return FileResponse(dist / "index.html")

    return app
