"""Private channel to recipients the operator has added by hand. Signed, and always logged."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from baitline.db import AuditLog, Conversation, IndicatorRow, Recipient, Report, Sighting
from baitline.intel.confidence import is_verified
from baitline.models import ReviewStatus, utcnow

KINDS = ("bank", "telco", "law_enforcement", "platform", "researcher")
WARNING = (
    "Bank accounts and phone numbers may belong to money mules or to victims of account takeover. "
    "Investigate before acting. Do not publish."
)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def add_recipient(
    s: AsyncSession, *, name: str, kind: str, contact: str, actor: str
) -> tuple[Recipient, str]:
    """Returns the recipient and its token. The token is shown once and only its hash is kept."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    token = "blt_" + secrets.token_urlsafe(32)
    r = Recipient(name=name, kind=kind, contact=contact, token_hash=_hash(token))
    s.add(r)
    await s.flush()
    s.add(AuditLog(actor=actor, action="recipient_added", detail={"id": r.id, "name": name}))
    return r, token


async def recipient_for(s: AsyncSession, token: str) -> Recipient | None:
    return await s.scalar(
        select(Recipient).where(Recipient.token_hash == _hash(token), Recipient.active.is_(True))
    )


def load_key(data_dir: Path) -> Ed25519PrivateKey:
    path = data_dir / "signing_key.pem"
    if path.exists():
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        assert isinstance(key, Ed25519PrivateKey)
        return key
    key = Ed25519PrivateKey.generate()
    path.parent.mkdir(parents=True, exist_ok=True)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    return key


def public_key_b64(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def _canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sign(payload: dict[str, Any], key: Ed25519PrivateKey) -> dict[str, Any]:
    return {
        "payload": payload,
        "algorithm": "ed25519",
        "public_key": public_key_b64(key),
        "signature": base64.b64encode(key.sign(_canonical(payload))).decode(),
    }


def verify(signed: dict[str, Any], expected_public_key: str) -> bool:
    """Check a bundle against a public key obtained out of band."""
    try:
        if signed["public_key"] != expected_public_key:
            return False
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(expected_public_key))
        key.verify(base64.b64decode(signed["signature"]), _canonical(signed["payload"]))
    except (InvalidSignature, KeyError, ValueError, TypeError):
        return False
    return True


async def bundle(
    s: AsyncSession,
    recipient: Recipient,
    *,
    instance: str,
    review_mode: str,
    key: Ed25519PrivateKey,
    actor: str,
    include_unverified: bool = False,
) -> dict[str, Any]:
    """Every shareable indicator with its evidence. Rejected ones and possible victims stay out."""
    rows = await s.scalars(
        select(IndicatorRow)
        .where(IndicatorRow.status != ReviewStatus.REJECTED)
        .order_by(IndicatorRow.id)
    )
    items = []
    for r in rows:
        verified = is_verified(r, review_mode)
        if not verified and not include_unverified:
            continue
        seen = (
            await s.execute(
                select(Sighting, Conversation.channel, Conversation.started_at, Report.scam_type)
                .join(Conversation, Conversation.id == Sighting.conversation_id)
                .outerjoin(Report, Report.conversation_id == Conversation.id)
                .where(
                    Sighting.indicator_id == r.id,
                    (Conversation.flagged.is_(False)) | (Conversation.human_review == "scam"),
                )
            )
        ).all()
        if not seen:
            continue
        items.append(
            {
                "type": r.type,
                "value": r.value,
                "details": r.details,
                "confidence": r.confidence,
                "status": r.status,
                "verified": verified,
                "sightings": [
                    {
                        "conversation": sg.conversation_id,
                        "channel": channel,
                        "at": at.isoformat(),
                        "scam_type": kind,
                        "turn": sg.turn_idx,
                        "quote": sg.quote,
                    }
                    for sg, channel, at, kind in seen
                ],
            }
        )
    payload = {
        "format": "baitline-trusted-bundle",
        "version": 1,
        "instance": instance,
        "recipient": {"id": recipient.id, "name": recipient.name},
        "generated_at": utcnow().isoformat(),
        "warning": WARNING,
        "indicators": items,
    }
    s.add(
        AuditLog(
            actor=actor,
            action="trusted_export",
            detail={
                "recipient": recipient.id,
                "name": recipient.name,
                "indicators": len(items),
                "include_unverified": include_unverified,
            },
        )
    )
    return sign(payload, key)
