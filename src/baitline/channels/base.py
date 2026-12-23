"""Common channel behaviour. ``send`` is final: every message needs a valid permit."""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from typing import Any

from baitline.costs import add_cost
from baitline.engine.conversation import Engine, Inbound, Reply
from baitline.safety.outbound import KillSwitch, OutboundBlocked, SendPermit

log = logging.getLogger("baitline.channels")


class ChannelAdapter(ABC):
    channel: str
    provider: str

    def __init__(self, engine: Engine):
        self.engine = engine
        self.settings = engine.settings
        self._seen: dict[str, None] = {}
        self._tasks: set[asyncio.Task[Any]] = set()

    async def send(self, permit: SendPermit, context: dict[str, Any] | None = None) -> None:
        """Deliver exactly the text and recipient the permit was issued for."""
        permit.redeem(self.channel)
        await self._deliver(permit.recipient, permit.text, context or {})
        cost = self.message_cost()
        if cost:
            async with self.engine.db.session() as s:
                await add_cost(s, permit.conversation_id, self.provider, "message", 1, cost)

    @abstractmethod
    async def _deliver(self, recipient: str, text: str, context: dict[str, Any]) -> None:
        """Provider call. Only ``send`` may call this."""

    def message_cost(self) -> float:
        return 0.0

    def is_repeat(self, message_id: str) -> bool:
        """Providers deliver webhooks again when they are unsure, so each message counts once."""
        if not message_id:
            return False
        if message_id in self._seen:
            return True
        self._seen[message_id] = None
        while len(self._seen) > 5000:
            self._seen.pop(next(iter(self._seen)))
        return False

    async def receive(self, i: Inbound, context: dict[str, Any] | None = None) -> Reply | None:
        if self.is_repeat(str(i.meta.get("message_id", ""))):
            return None
        reply = await self.engine.handle(i)
        if reply:
            self._spawn(self._send_later(reply, context or {}))
        return reply

    async def _send_later(self, reply: Reply, context: dict[str, Any]) -> None:
        # Wait in short steps so the kill switch works during the pause too.
        left = reply.delay_s
        while left > 0 and not KillSwitch.engaged:
            await asyncio.sleep(min(1.0, left))
            left -= 1.0
        try:
            await self.send(reply.permit, context)
        except OutboundBlocked as e:
            log.warning("not sent: %s", e)
        except Exception:
            log.exception("%s could not deliver a reply", self.provider)

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def start(self) -> None:  # noqa: B027 - optional hook
        """Start polling, for channels that need it."""

    async def stop(self) -> None:
        for t in list(self._tasks):
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def is_forwarder(self, sender: str) -> bool:
        return sender.strip().lower() in {f.strip().lower() for f in self.settings.forwarders}
