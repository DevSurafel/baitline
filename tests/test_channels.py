import asyncio
import base64
import email.policy
import json
import time
from email.message import EmailMessage

import httpx
import pytest
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import select
from twilio.request_validator import RequestValidator

from baitline.api.app import create_app
from baitline.channels.email import EmailAdapter, body_text, is_automated
from baitline.channels.messaging import TwilioSMS, WhatsAppAdapter
from baitline.channels.signatures import meta_ok, telnyx_ok, twilio_ok
from baitline.channels.telegram import TelegramAdapter
from baitline.db import Conversation, Turn
from baitline.engine.conversation import Inbound
from baitline.models import Channel, utcnow
from baitline.safety.outbound import OutboundBlocked

TWILIO = dict(
    twilio_account_sid="ACtest", twilio_auth_token="tok", twilio_number="+12025550100",
    public_base_url="https://bait.example",
)  # fmt: skip


@pytest.fixture(autouse=True)
def _no_delays(monkeypatch):
    monkeypatch.setattr("baitline.engine.conversation.Engine._delay", lambda *a: 0.0)


async def drain(adapter):
    await asyncio.gather(*list(adapter._tasks))


# -- signatures ---------------------------------------------------------------------------------------
def test_twilio_signature_matches_official_sdk():
    params = {"From": "+15550100", "Body": "héllo & more", "CallSid": "CA1"}
    url = "https://bait.example/webhooks/twilio/sms?x=1"
    good = RequestValidator("tok").compute_signature(url, params)
    assert twilio_ok("tok", url, params, good)
    assert not twilio_ok("tok", url, {**params, "Body": "x"}, good)
    assert not twilio_ok("tok", url, params, "")


def _telnyx_keys():
    key = Ed25519PrivateKey.generate()
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return key, base64.b64encode(raw).decode()


def test_telnyx_signature():
    key, pub = _telnyx_keys()
    ts, body = str(int(time.time())), b'{"a":1}'
    sig = base64.b64encode(key.sign(ts.encode() + b"|" + body)).decode()
    assert telnyx_ok(pub, ts, body, sig)
    assert not telnyx_ok(pub, ts, b"{}", sig)
    old = str(int(time.time()) - 400)
    assert not telnyx_ok(
        pub, old, body, base64.b64encode(key.sign(old.encode() + b"|" + body)).decode()
    )
    assert not telnyx_ok(pub, "x", body, "x")


# -- telegram -----------------------------------------------------------------------------------------
@respx.mock
async def test_telegram_replies_only_to_people(make_engine):
    e = await make_engine(telegram_bot_token="1:abc", forwarders=["99"])
    a = TelegramAdapter(e)
    base = "https://api.telegram.org/bot1:abc"

    def upd(n, chat, text, kind="private", bot=False):
        return {"update_id": n, "message": {"message_id": n, "date": 1, "text": text,
                "chat": {"id": chat, "type": kind}, "from": {"id": chat, "is_bot": bot, "first_name": "K"}}}  # fmt: skip

    respx.post(f"{base}/getUpdates").respond(
        json={"ok": True, "result": [
            upd(5, 42, "Hello, invest in our trading platform"), upd(6, 43, "hi", kind="group"),
            upd(7, 44, "hi", bot=True), upd(8, 99, "I got this: pay at www.fix-pc.example"),
        ]}
    )  # fmt: skip
    sent = respx.post(f"{base}/sendMessage").respond(json={"ok": True, "result": {}})
    assert await a.poll_once(0) == 4
    await drain(a)
    assert sent.call_count == 1
    assert json.loads(sent.calls[0].request.content)["chat_id"] == 42
    assert a._offset == 9


@respx.mock
async def test_telegram_errors_never_show_the_token(make_engine):
    a = TelegramAdapter(await make_engine(telegram_bot_token="1:SECRET"))
    respx.post(url__regex=".*").respond(403, json={"ok": False, "description": "Forbidden"})
    with pytest.raises(RuntimeError) as err:
        await a._call("sendMessage", chat_id=1, text="x")
    assert "SECRET" not in str(err.value)


# -- email --------------------------------------------------------------------------------------------
MAIL = dict(imap_host="i", smtp_host="s", email_user="bait@home.example", email_password="p")


def mail(**headers) -> bytes:
    m = EmailMessage(policy=email.policy.SMTP)
    base = {"From": "Prince <prince@win.example>", "To": "bait@home.example", "Subject": "You have won",
            "Message-ID": "<1@win.example>", "Authentication-Results": "mx.home.example; dmarc=pass"}  # fmt: skip
    for k, v in {**base, **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
        m[k] = v
    m.set_content("Claim your lottery prize.\n\nOn Monday X wrote:\n> old text")
    return m.as_bytes()


async def test_email_reply_stays_in_thread(make_engine, monkeypatch):
    a = EmailAdapter(await make_engine(**MAIL))
    out = []
    monkeypatch.setattr(a, "_smtp_send", out.append)
    await a.on_message(mail(Reply_To="other@third.example"))
    await drain(a)
    (m,) = out
    assert (
        m["To"] == "prince@win.example"
    )  # never the Reply-To, which could be an innocent third party
    assert m["Subject"] == "Re: You have won"
    assert m["In-Reply-To"] == "<1@win.example>"


async def test_email_loops_and_forwards_get_no_reply(make_engine, monkeypatch):
    a = EmailAdapter(await make_engine(**MAIL, forwarders=["me@home.example"]))
    out = []
    monkeypatch.setattr(a, "_smtp_send", out.append)
    for headers in [
        dict(From="no-reply@x.example"), dict(From="MAILER-DAEMON@x.example"), dict(Auto_Submitted="auto-replied"),
        dict(Precedence="bulk"), dict(List_Id="<l.x.example>"), dict(From="bait@home.example"),
        dict(From="me@home.example"),
    ]:  # fmt: skip
        await a.on_message(mail(**headers))
    await drain(a)
    assert out == []
    async with a.engine.db.session() as s:
        (only,) = list(await s.scalars(select(Conversation)))  # the forwarded one was analysed
        assert only.end_reason == "forwarded_for_analysis"


async def test_spoofed_senders_are_never_answered(make_engine, monkeypatch):
    a = EmailAdapter(await make_engine(**MAIL))
    out = []
    monkeypatch.setattr(a, "_smtp_send", out.append)
    await a.on_message(mail(Authentication_Results="mx; spf=fail; dkim=none; dmarc=fail"))
    await drain(a)
    assert out == []


@pytest.mark.parametrize(
    "header,ok",
    [
        ("mx; dmarc=pass header.from=win.example", True),
        ("mx; dkim=pass header.d=mail.win.example", True),
        ("mx; spf=pass smtp.mailfrom=bounce@win.example", True),
        ("mx; dkim=pass header.d=evil.example", False),
        ("mx; spf=pass smtp.mailfrom=x@evil.example", False),
        ("mx; spf=fail smtp.mailfrom=x@win.example; dkim=fail header.d=win.example", False),
    ],
)
def test_sender_authentication(header, ok):
    from baitline.channels.email import is_authenticated

    m = email.message_from_bytes(mail(Authentication_Results=header), policy=email.policy.default)
    assert is_authenticated(m) is ok


def test_first_header_wins():
    from baitline.channels.email import is_authenticated

    raw = b"Authentication-Results: mx; dmarc=fail\r\n" + mail()
    assert not is_authenticated(email.message_from_bytes(raw, policy=email.policy.default))


async def test_repeated_webhooks_count_once(make_engine):
    a = TwilioSMS(await make_engine(**TWILIO))
    assert not a.is_repeat("SM1") and a.is_repeat("SM1") and not a.is_repeat("")


def test_email_parsing():
    m = email.message_from_bytes(mail(), policy=email.policy.default)
    assert body_text(m) == "Claim your lottery prize."
    assert not is_automated(m)
    h = EmailMessage()
    h.set_content(
        '<p>Pay <a href="http://evil.example/x">here</a></p><script>x</script>', subtype="html"
    )
    assert "http://evil.example/x" in body_text(h) and "script" not in body_text(h)


# -- SMS and WhatsApp ----------------------------------------------------------------------------------
@respx.mock
async def test_sms_goes_only_to_the_sender(make_engine):
    e = await make_engine(**TWILIO, sms_usd_per_message=0.01)
    a = TwilioSMS(e)
    route = respx.post("https://api.twilio.com/2010-04-01/Accounts/ACtest/Messages.json").respond(
        201, json={}
    )
    await a.receive(Inbound(Channel.SMS, "twilio", "+447700900123", "Your parcel is on hold"))
    await drain(a)
    body = dict(httpx.QueryParams(route.calls[0].request.content.decode()))
    assert body["To"] == "+447700900123" and body["From"] == "+12025550100"
    from baitline.costs import spent_today

    async with e.db.session() as s:
        assert await spent_today(s) == pytest.approx(0.01)


@respx.mock
async def test_whatsapp_window_is_enforced(make_engine):
    from datetime import timedelta

    e = await make_engine(
        whatsapp_token="t", whatsapp_phone_number_id="7", whatsapp_escalation_contact="me@x.example"
    )
    a = WhatsAppAdapter(e)
    route = respx.post("https://graph.facebook.com/v26.0/7/messages").respond(json={})
    await a.receive(Inbound(Channel.WHATSAPP, "whatsapp", "155", "Hi, crypto investment?"))
    await drain(a)
    sent = json.loads(route.calls[0].request.content)
    assert sent["to"] == "155" and "me@x.example" in sent["text"]["body"]
    reply = await e.handle(Inbound(Channel.WHATSAPP, "whatsapp", "155", "Send USDT now"))
    async with e.db.session() as s:
        for t in await s.scalars(select(Turn)):
            t.at = utcnow() - timedelta(hours=25)
    with pytest.raises(OutboundBlocked):
        await a.send(reply.permit)
    assert route.call_count == 1


# -- webhooks over HTTP -----------------------------------------------------------------------------------
def test_twilio_voice_webhook(make_settings):
    app = create_app(make_settings(**TWILIO))
    with TestClient(app) as c:
        url, form = (
            "https://bait.example/webhooks/twilio/voice",
            {"CallSid": "CA1", "From": "+15550100"},
        )
        assert c.post("/webhooks/twilio/voice", data=form).status_code == 403
        sig = {"X-Twilio-Signature": RequestValidator("tok").compute_signature(url, form)}
        r = c.post("/webhooks/twilio/voice", data=form, headers=sig)
        assert '<Stream url="wss://bait.example/ws/twilio">' in r.text and 'name="token"' in r.text
        # a stream without a valid token is refused
        with c.websocket_connect("/ws/twilio") as ws:
            ws.send_json({"event": "connected"})
            ws.send_json(
                {
                    "event": "start",
                    "streamSid": "MZ1",
                    "start": {"callSid": "CA1", "customParameters": {"token": "no"}},
                }
            )
            assert ws.receive()["code"] == 1008
        auth = {"Authorization": "Bearer test-token-0123456789"}
        c.post("/api/kill-switch", json={"on": True}, headers=auth)
        assert "<Reject" in c.post("/webhooks/twilio/voice", data=form, headers=sig).text


@respx.mock
def test_telnyx_voice_webhook(make_settings):
    key, pub = _telnyx_keys()
    app = create_app(
        make_settings(
            telnyx_api_key="K",
            telnyx_public_key=pub,
            telnyx_number="+1",
            public_base_url="https://bait.example",
        )
    )
    answer = respx.post("https://api.telnyx.com/v2/calls/v3:abc/actions/answer").respond(json={})

    def post(c, data):
        body, ts = json.dumps({"data": data}).encode(), str(int(time.time()))
        sig = base64.b64encode(key.sign(ts.encode() + b"|" + body)).decode()
        h = {"telnyx-timestamp": ts, "telnyx-signature-ed25519": sig}
        return c.post("/webhooks/telnyx/voice", content=body, headers=h)

    with TestClient(app) as c:
        assert c.post("/webhooks/telnyx/voice", content=b"{}").status_code == 403
        p = {"call_control_id": "v3:abc", "from": "+15550100", "direction": "incoming"}
        post(c, {"event_type": "call.initiated", "payload": {**p, "direction": "outgoing"}})
        assert answer.call_count == 0
        assert post(c, {"event_type": "call.initiated", "payload": p}).status_code == 200
    sent = json.loads(answer.calls[0].request.content)
    assert sent["stream_url"].startswith("wss://bait.example/ws/telnyx?token=")
    assert sent["stream_bidirectional_mode"] == "rtp"


def test_whatsapp_webhook(make_settings):
    app = create_app(
        make_settings(
            whatsapp_token="t",
            whatsapp_phone_number_id="7",
            whatsapp_app_secret="s",
            whatsapp_verify_token="v",
        )
    )
    with TestClient(app) as c:
        q = {"hub.mode": "subscribe", "hub.verify_token": "v", "hub.challenge": "123"}
        assert c.get("/webhooks/whatsapp", params=q).text == "123"
        assert c.get("/webhooks/whatsapp", params={**q, "hub.verify_token": "x"}).status_code == 403
        assert c.post("/webhooks/whatsapp", content=b"{}").status_code == 403
    assert meta_ok(
        "s", b"{}", "sha256=" + __import__("hmac").new(b"s", b"{}", "sha256").hexdigest()
    )


@respx.mock
async def test_whatsapp_user_without_a_phone_number(make_settings):
    """A person with a username is identified by from_user_id, and answered through "recipient"."""
    import hashlib
    import hmac

    route = respx.post("https://graph.facebook.com/v26.0/7/messages").respond(json={})
    app = create_app(
        make_settings(whatsapp_token="t", whatsapp_phone_number_id="7", whatsapp_app_secret="s")
    )
    user = "US.13491208655302741918"
    text = {"type": "text", "text": {"body": "Your computer has a virus"}}
    messages = [{"id": "a", "from_user_id": user, **text}, {"id": "b", **text}]
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": messages}}]}]}).encode()
    sig = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
    with TestClient(app) as c:
        r = c.post("/webhooks/whatsapp", content=body, headers={"x-hub-signature-256": sig})
        assert r.status_code == 200
        c.portal.call(drain, app.state.adapters["whatsapp"])
    assert route.call_count == 1  # the message that names no sender is ignored
    sent = json.loads(route.calls[0].request.content)
    assert sent["recipient"] == user and "to" not in sent


def test_access_log_hides_query_strings():
    import logging

    from baitline.cli import hide_query

    args = ("1.2.3.4:5", "GET", "/webhooks/whatsapp?hub.verify_token=secret", "1.1", 200)
    rec = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d', args, None)
    assert hide_query(rec) and "secret" not in rec.getMessage()
