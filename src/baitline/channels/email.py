"""E-mail over IMAP and SMTP with the standard library.

It answers only messages that arrived in the bait inbox, to the address that sent them, inside the
same thread. Bounces, mailing lists and automatic replies are ignored to prevent mail loops.
"""

from __future__ import annotations

import asyncio
import email
import email.policy
import html
import imaplib
import logging
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
from typing import Any

from baitline.channels.base import ChannelAdapter
from baitline.engine.conversation import Engine, Inbound
from baitline.intel.extract import registered_domain
from baitline.models import Channel

log = logging.getLogger("baitline.email")
AUTOMATED = re.compile(r"^(?:no-?reply|do-?not-?reply|mailer-daemon|postmaster|bounces?)\b", re.I)


def is_automated(msg: EmailMessage) -> bool:
    sender = parseaddr(str(msg.get("From", "")))[1]
    return bool(
        not sender
        or AUTOMATED.match(sender)
        or str(msg.get("Auto-Submitted", "no")).lower() != "no"
        or str(msg.get("Precedence", "")).lower() in ("bulk", "list", "junk")
        or msg.get("List-Id")
        or msg.get("X-Autoreply")
    )


def is_authenticated(msg: EmailMessage) -> bool:
    """True when our own mail host confirmed the sender's domain (SPF, DKIM or DMARC).

    Scammers often write an innocent person's address in "From". Only the first
    Authentication-Results header counts, because the receiving host adds it on top; lower ones may
    have been written by the sender.
    """
    results = msg.get_all("Authentication-Results") or []
    if not results:
        return False
    head = " ".join(str(results[0]).split()).lower()
    if re.search(r"\bdmarc=pass\b", head):
        return True
    domain = parseaddr(str(msg.get("From", "")))[1].rpartition("@")[2].lower()
    ours = registered_domain(domain) or domain
    for pattern in (
        r"\bdkim=pass\b[^;]*?\bheader\.(?:d=|i=[^@;\s]*@)([\w.-]+)",
        r"\bspf=pass\b[^;]*?\bsmtp\.mailfrom=(?:[^@;\s]*@)?([\w.-]+)",
    ):
        for m in re.finditer(pattern, head):
            if (registered_domain(m[1]) or m[1]) == ours or m[1].endswith(f".{domain}"):
                return True
    return False


def body_text(msg: EmailMessage) -> str:
    """Plain text of a message, without the quoted history."""
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        text = str(part.get_content())
    except (LookupError, UnicodeDecodeError):
        text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")  # type: ignore[union-attr]
    if part.get_content_subtype() == "html":
        text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
        text = re.sub(r'(?i)<a [^>]*href="([^"]+)"[^>]*>', r" \1 ", text)
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    kept = []
    for line in text.splitlines():
        if re.match(r"^\s*(?:On .+ wrote:|-{2,} ?Original Message)", line):
            break
        if not line.lstrip().startswith(">"):
            kept.append(line.strip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def _header(value: Any) -> str:
    return re.sub(r"[\r\n]+", " ", str(value or "")).strip()


class EmailAdapter(ChannelAdapter):
    channel = Channel.EMAIL
    provider = "smtp"

    def __init__(self, engine: Engine):
        super().__init__(engine)
        s = self.settings
        if not (s.imap_host and s.smtp_host and s.email_user and s.email_password):
            raise ValueError(
                "BAITLINE_IMAP_HOST, SMTP_HOST, EMAIL_USER and EMAIL_PASSWORD are needed"
            )

    # -- receiving
    def _fetch(self) -> list[bytes]:
        s = self.settings
        assert s.imap_host and s.email_user and s.email_password
        out: list[bytes] = []
        with imaplib.IMAP4_SSL(
            s.imap_host, s.imap_port, ssl_context=ssl.create_default_context(), timeout=30
        ) as box:
            box.login(s.email_user, s.email_password.get_secret_value())
            box.select("INBOX")
            _, found = box.search(None, "UNSEEN")
            for num in found[0].split()[:20]:
                _, data = box.fetch(num, "(RFC822)")  # marks the message as seen
                if data and isinstance(data[0], tuple):
                    out.append(data[0][1])
        return out

    async def start(self) -> None:
        self._spawn(self._poll())

    async def _poll(self) -> None:
        while True:
            try:
                for raw in await asyncio.to_thread(self._fetch):
                    await self.on_message(raw)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.error("mailbox check failed: %s", type(e).__name__)
            await asyncio.sleep(self.settings.email_poll_s)

    async def on_message(self, raw: bytes) -> None:
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        assert isinstance(msg, EmailMessage)
        sender = parseaddr(str(msg.get("From", "")))[1].lower()
        if is_automated(msg) or sender == (self.settings.email_user or "").lower():
            return
        subject = _header(msg.get("Subject"))
        text = body_text(msg)
        if not text and not subject:
            return
        reply_to = parseaddr(str(msg.get("Reply-To", "")))[1].lower()
        meta = {"subject": subject[:300], "reply_to": reply_to}
        inbound = Inbound(
            Channel.EMAIL, self.provider, sender, f"{subject}\n{text}".strip(), meta=meta
        )
        meta["message_id"] = _header(msg.get("Message-ID"))
        if self.settings.email_require_auth and not is_authenticated(msg):
            if not self.is_repeat(meta["message_id"]):
                await self.engine.analyse_only(inbound)  # maybe spoofed: learn from it, say nothing
            return
        if self.is_forwarder(sender):
            await self.engine.analyse_only(inbound)
            return
        await self.receive(
            inbound,
            {
                "subject": subject,
                "message_id": _header(msg.get("Message-ID")),
                "references": _header(msg.get("References")),
            },
        )

    # -- sending
    def build(self, recipient: str, text: str, context: dict[str, Any]) -> EmailMessage:
        out = EmailMessage()
        out["From"] = self.settings.email_user
        out["To"] = recipient
        subject = context.get("subject") or "your message"
        out["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        out["Message-ID"] = make_msgid(
            domain=(self.settings.email_user or "x@localhost").split("@")[-1]
        )
        if mid := context.get("message_id"):
            out["In-Reply-To"] = mid
            out["References"] = f"{context.get('references', '')} {mid}".strip()
        out.set_content(text)
        return out

    async def _deliver(self, recipient: str, text: str, context: dict[str, Any]) -> None:
        await asyncio.to_thread(self._smtp_send, self.build(recipient, text, context))

    def _smtp_send(self, message: EmailMessage) -> None:
        s = self.settings
        assert s.smtp_host and s.email_user and s.email_password
        ctx = ssl.create_default_context()
        if s.smtp_port == 465:
            with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, context=ctx, timeout=30) as smtp:
                smtp.login(s.email_user, s.email_password.get_secret_value())
                smtp.send_message(message)
        else:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as smtp:
                smtp.starttls(context=ctx)
                smtp.login(s.email_user, s.email_password.get_secret_value())
                smtp.send_message(message)
