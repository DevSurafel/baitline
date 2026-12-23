"""Webhook signature checks, so nobody can fake an inbound message."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections.abc import Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def twilio_ok(auth_token: str, url: str, params: Mapping[str, str], signature: str) -> bool:
    """HMAC-SHA1 over the URL followed by the sorted parameters.

    https://www.twilio.com/docs/usage/webhooks/webhooks-security
    """
    payload = url + "".join(k + params[k] for k in sorted(params))
    digest = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(), signature or "")


def telnyx_ok(
    public_key_b64: str, timestamp: str, payload: bytes, signature_b64: str, *, max_age_s: int = 300
) -> bool:
    """Ed25519 over ``timestamp|payload``, at most five minutes old.

    https://developers.telnyx.com/docs/messaging/messages/receiving-webhooks
    """
    try:
        if abs(time.time() - int(timestamp)) > max_age_s:
            return False
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        key.verify(base64.b64decode(signature_b64), timestamp.encode() + b"|" + payload)
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def meta_ok(app_secret: str, body: bytes, header: str) -> bool:
    """``X-Hub-Signature-256: sha256=<hex>`` over the raw body.

    https://developers.facebook.com/docs/graph-api/webhooks/getting-started
    """
    digest = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={digest}", header or "")
