"""Inbound-only rule, enforced in code.

A channel can only send with a :class:`SendPermit`. Only :class:`OutboundGuard` can create one, and it
does so only as an answer to a message the other side sent first. Permits are bound to one recipient
and one exact text, and work once.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from baitline.db import KV, AuditLog, Conversation, Turn
from baitline.models import Role

_KEY = object()


class OutboundBlocked(RuntimeError):
    """Raised whenever something tries to send without the right to."""


@dataclass
class SendPermit:
    conversation_id: str
    channel: str
    recipient: str
    text: str
    _key: object = field(repr=False, default=None)
    _used: bool = field(default=False, repr=False)

    def __post_init__(self) -> None:
        if self._key is not _KEY:
            raise OutboundBlocked("permits can only be issued by OutboundGuard")

    def redeem(self, channel: str) -> None:
        if self._used:
            raise OutboundBlocked("permit already used")
        if channel != self.channel:
            raise OutboundBlocked(f"permit is for {self.channel}, not {channel}")
        if KillSwitch.engaged:
            raise OutboundBlocked("kill switch is on")
        self._used = True


class KillSwitch:
    """Stops every conversation at once. In memory for speed, in the database for restarts."""

    engaged: bool = False
    _engaged_at: float = float("-inf")
    _lock = threading.Lock()
    KEY = "kill_switch"

    @classmethod
    async def load(cls, s: AsyncSession) -> bool:
        row = await s.get(KV, cls.KEY)
        on = bool(row and row.value.get("on"))
        if not on and time.monotonic() - cls._engaged_at < 5:
            return cls.engaged  # just pressed; the database write may still be in flight
        cls.engaged = on
        return on

    @classmethod
    async def set(cls, s: AsyncSession, on: bool, actor: str) -> None:
        with cls._lock:
            cls.engaged = on
            cls._engaged_at = time.monotonic() if on else float("-inf")
        row = await s.get(KV, cls.KEY)
        if row:
            row.value = {"on": on}
        else:
            s.add(KV(key=cls.KEY, value={"on": on}))
        s.add(AuditLog(actor=actor, action="kill_switch", detail={"on": on}))


class OutboundGuard:
    @staticmethod
    async def permit(s: AsyncSession, conv: Conversation, text: str) -> SendPermit:
        """Issue a permit if the scammer started this conversation and spoke last."""
        if KillSwitch.engaged:
            raise OutboundBlocked("kill switch is on")
        turns = (
            await s.scalars(select(Turn).where(Turn.conversation_id == conv.id).order_by(Turn.idx))
        ).all()
        if not turns or turns[0].role == Role.PERSONA:
            raise OutboundBlocked("Baitline never starts a conversation")
        if turns[-1].role == Role.PERSONA:
            raise OutboundBlocked("already replied; waiting for the other side")
        return SendPermit(conv.id, conv.channel, conv.counterpart, text, _KEY)
