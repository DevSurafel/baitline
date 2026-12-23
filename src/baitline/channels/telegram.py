"""Telegram, using only the official Bot API: https://core.telegram.org/bots/api

Bots cannot message people who have not written to them first, which matches our inbound-only rule.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from baitline.channels.base import ChannelAdapter
from baitline.engine.conversation import Engine, Inbound
from baitline.models import Channel

log = logging.getLogger("baitline.telegram")


class TelegramAdapter(ChannelAdapter):
    channel = Channel.TELEGRAM
    provider = "telegram"

    def __init__(self, engine: Engine, client: httpx.AsyncClient | None = None):
        super().__init__(engine)
        token = self.settings.telegram_bot_token
        if token is None:
            raise ValueError("BAITLINE_TELEGRAM_BOT_TOKEN is not set")
        self._base = f"https://api.telegram.org/bot{token.get_secret_value()}"
        self._http = client or httpx.AsyncClient(timeout=60)
        self._offset = 0

    async def _call(self, method: str, **params: Any) -> Any:
        r = await self._http.post(f"{self._base}/{method}", json=params)
        data = r.json()
        if not data.get("ok"):
            # The URL holds the bot token, so never log or raise it.
            raise RuntimeError(
                f"Telegram {method} failed: {data.get('description', r.status_code)}"
            )
        return data["result"]

    async def _deliver(self, recipient: str, text: str, context: dict[str, Any]) -> None:
        await self._call("sendMessage", chat_id=int(recipient), text=text[:4096])

    async def start(self) -> None:
        self._spawn(self._poll())

    async def _poll(self) -> None:
        while True:
            try:
                await self.poll_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.error("polling failed (%s); retrying", type(e).__name__)
                await asyncio.sleep(5)

    async def poll_once(self, timeout: int = 50) -> int:
        updates = await self._call(
            "getUpdates", offset=self._offset, timeout=timeout, allowed_updates=["message"]
        )
        for u in updates:
            self._offset = max(self._offset, u["update_id"] + 1)
            await self.on_update(u)
        return len(updates)

    async def on_update(self, update: dict[str, Any]) -> None:
        msg = update.get("message") or {}
        chat, sender, text = msg.get("chat") or {}, msg.get("from") or {}, msg.get("text")
        if chat.get("type") != "private" or sender.get("is_bot") or not text:
            return
        if text.strip().lower() == "/start":
            text = "Hello"
        inbound = Inbound(
            Channel.TELEGRAM,
            self.provider,
            str(chat["id"]),
            text,
            meta={"username": sender.get("username", "")},
        )
        if self.is_forwarder(str(chat["id"])):
            await self.engine.analyse_only(inbound)
        else:
            await self.receive(inbound)
