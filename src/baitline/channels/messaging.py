"""SMS through Twilio or Telnyx, and WhatsApp through Meta's Cloud API. Replies only."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import select

from baitline.channels.base import ChannelAdapter
from baitline.db import Conversation, Turn
from baitline.engine.conversation import Engine
from baitline.models import Channel, Role, utcnow
from baitline.safety.outbound import OutboundBlocked


class _Http(ChannelAdapter):
    def __init__(self, engine: Engine, client: httpx.AsyncClient | None = None):
        super().__init__(engine)
        self._http = client or httpx.AsyncClient(timeout=20)

    def _check(self, r: httpx.Response) -> None:
        if r.is_error:
            raise RuntimeError(f"{self.provider} refused the message: HTTP {r.status_code}")


class TwilioSMS(_Http):
    """https://www.twilio.com/docs/messaging/api/message-resource"""

    channel = Channel.SMS
    provider = "twilio"

    def message_cost(self) -> float:
        return self.settings.sms_usd_per_message

    async def _deliver(self, recipient: str, text: str, context: dict[str, Any]) -> None:
        s = self.settings
        assert s.twilio_account_sid and s.twilio_auth_token and s.twilio_number
        r = await self._http.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json",
            data={"To": recipient, "From": s.twilio_number, "Body": text[:1600]},
            auth=(s.twilio_account_sid, s.twilio_auth_token.get_secret_value()),
        )
        self._check(r)


class TelnyxSMS(_Http):
    """https://developers.telnyx.com/docs/messaging/messages/send-message"""

    channel = Channel.SMS
    provider = "telnyx"

    def message_cost(self) -> float:
        return self.settings.sms_usd_per_message

    async def _deliver(self, recipient: str, text: str, context: dict[str, Any]) -> None:
        s = self.settings
        assert s.telnyx_api_key and s.telnyx_number
        r = await self._http.post(
            "https://api.telnyx.com/v2/messages",
            json={"from": s.telnyx_number, "to": recipient, "text": text[:1600]},
            headers={"Authorization": f"Bearer {s.telnyx_api_key.get_secret_value()}"},
        )
        self._check(r)


class WhatsAppAdapter(_Http):
    """Free-form replies inside the 24-hour customer service window. Templates are never used.

    https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages
    """

    channel = Channel.WHATSAPP
    provider = "whatsapp"
    WINDOW = timedelta(hours=24)

    def message_cost(self) -> float:
        return self.settings.whatsapp_usd_per_message

    async def _deliver(self, recipient: str, text: str, context: dict[str, Any]) -> None:
        s = self.settings
        assert s.whatsapp_token and s.whatsapp_phone_number_id
        async with self.engine.db.session() as db:
            row = (
                await db.execute(
                    select(Turn.at, Turn.idx)
                    .join(Conversation, Conversation.id == Turn.conversation_id)
                    .where(
                        Conversation.channel == Channel.WHATSAPP,
                        Conversation.counterpart == recipient,
                        Turn.role == Role.SCAMMER,
                    )
                    .order_by(Turn.at.desc())
                    .limit(1)
                )
            ).first()
        if row is None or utcnow() - row.at >= self.WINDOW:
            raise OutboundBlocked("outside WhatsApp's 24-hour customer service window")
        if row.idx == 0 and s.whatsapp_escalation_contact:
            # Meta's policy asks automated accounts to offer a way to reach a person.
            text = f"{text}\n\nTo reach a person: {s.whatsapp_escalation_contact}"
        # A phone number is digits only. Anything else is a business-scoped user ID.
        field = "to" if recipient.lstrip("+").isdigit() else "recipient"
        r = await self._http.post(
            f"https://graph.facebook.com/{s.whatsapp_api_version}/{s.whatsapp_phone_number_id}/messages",
            json={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                field: recipient,
                "type": "text",
                "text": {"preview_url": False, "body": text[:4096]},
            },
            headers={"Authorization": f"Bearer {s.whatsapp_token.get_secret_value()}"},
        )
        self._check(r)
