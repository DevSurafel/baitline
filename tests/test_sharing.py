import json

import httpx
import pytest
import respx
import stix2
from sqlalchemy import select

from baitline.db import AuditLog, IndicatorRow, Report
from baitline.intel.confidence import review
from baitline.models import Channel, ScamReport
from baitline.sharing import feed, templates, trusted
from baitline.sharing.chainabuse import Chainabuse, ChainabuseError

BTC = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
LINES = [
    "This is Kevin from Microsoft technical support, your computer has a virus.",
    f"Download AnyDesk from www.fix-pc-now.example and pay bitcoin to {BTC}",
    "Or use routing number 021000021, account number 000123456789.",
    "Call 212 555 0143 or mail kevin@fix-pc-now.example",
]


async def seed(e, chat, n=1, lines=LINES):
    for i in range(n):
        await chat(e, lines, channel=Channel.SMS, provider="twilio", who=f"+1202555010{i}")


async def approve_all(e):
    async with e.db.session() as s:
        for r in list(await s.scalars(select(IndicatorRow))):
            await review(s, r.id, approve=True, reviewer="ann")


async def test_nothing_is_public_without_review(make_engine, chat):
    e = await make_engine()
    await seed(e, chat, 5)
    async with e.db.session() as s:
        assert await feed.public_indicators(s, "human") == []


async def test_public_feed_never_holds_private_types(make_engine, chat):
    e = await make_engine()
    await seed(e, chat, 3)
    await approve_all(e)
    async with e.db.session() as s:
        data = await feed.feed_json(s, "T", "human")
        everything = (
            json.dumps(data)
            + await feed.feed_csv(s, "human")
            + await feed.feed_stix(s, "T", "human")
        )
    assert {i["type"] for i in data["indicators"]} == {"domain", "crypto_address"}
    for private in ["5550143", "000123456789", "021000021", "kevin@", "Kevin", "+1202555"]:
        assert private not in everything, private
    assert "anydesk.com" not in everything
    assert data["patterns"]["impersonated_brands"] == {"Microsoft": 3}


async def test_corroboration_needs_independent_sources(make_engine, chat):
    e = await make_engine()
    for i in range(5):  # the same caller five times counts once
        await chat(e, LINES, channel=Channel.SMS, provider="twilio", who="+12025550100")
        async with e.db.session() as s:
            ident = (await s.scalars(select(Report.conversation_id))).all()[-1]
        await e.end(ident, "operator")
    q = select(IndicatorRow).where(IndicatorRow.value == BTC)
    async with e.db.session() as s:
        assert (await s.scalar(q)).status == "unverified"
    await seed(e, chat, 3)
    async with e.db.session() as s:
        assert (await s.scalar(q)).status == "corroborated"
        assert await feed.public_indicators(s, "human") == []
        assert len(await feed.public_indicators(s, "either")) == 2


async def test_flagged_conversations_do_not_count(make_engine, chat):
    e = await make_engine()
    await seed(e, chat, 1, [*LINES, "They are forcing me to do this"])
    async with e.db.session() as s:
        assert (
            await s.scalar(select(IndicatorRow).where(IndicatorRow.value == BTC))
        ).confidence == 0
        r, _ = await trusted.add_recipient(
            s, name="Bank", kind="bank", contact="a@b.example", actor="t"
        )
        b = await trusted.bundle(
            s, r, instance="T", review_mode="human", key=_key(), actor="t", include_unverified=True
        )
    assert b["payload"]["indicators"] == []


def _key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    return Ed25519PrivateKey.generate()


async def test_stix_is_valid(make_engine, chat):
    e = await make_engine()
    await seed(e, chat)
    await approve_all(e)
    async with e.db.session() as s:
        text = await feed.feed_stix(s, "T", "human")
    b = stix2.parse(text)
    kinds = [o.type for o in b.objects]
    assert kinds.count("indicator") == 2 and "identity" in kinds
    assert all(o.spec_version == "2.1" for o in b.objects)


def test_csv_cannot_run_formulas():
    assert feed._csv_safe("=cmd()") == "'=cmd()"


async def test_trusted_bundle_is_signed_complete_and_logged(make_engine, chat, tmp_path):
    e = await make_engine()
    await seed(e, chat)
    await approve_all(e)
    key = trusted.load_key(tmp_path)
    assert (tmp_path / "signing_key.pem").stat().st_mode & 0o077 == 0
    async with e.db.session() as s:
        r, token = await trusted.add_recipient(
            s, name="Bank", kind="bank", contact="a@b.example", actor="t"
        )
        assert (await trusted.recipient_for(s, token)).id == r.id
        assert await trusted.recipient_for(s, "blt_wrong") is None
        assert token not in r.token_hash
        b = await trusted.bundle(s, r, instance="T", review_mode="human", key=key, actor="t")
        assert await s.scalar(select(AuditLog).where(AuditLog.action == "trusted_export"))
    values = {i["value"] for i in b["payload"]["indicators"]}
    assert {"000123456789", "+12125550143"} <= values
    pub = trusted.public_key_b64(key)
    again = json.loads(json.dumps(b))
    assert trusted.verify(again, pub)
    again["payload"]["indicators"][0]["value"] = "x"
    assert not trusted.verify(again, pub)
    assert not trusted.verify(b, trusted.public_key_b64(_key()))


@respx.mock
async def test_chainabuse(make_engine, chat):
    e = await make_engine()
    await seed(e, chat)
    q = select(IndicatorRow).where(IndicatorRow.value == BTC)
    from baitline.config import Settings

    with pytest.raises(ChainabuseError):
        Chainabuse(e.settings)
    off = Chainabuse(Settings(_env_file=None, chainabuse_api_key="k"))
    on = Chainabuse(
        Settings(
            _env_file=None,
            chainabuse_api_key="k",
            chainabuse_screening=True,
            chainabuse_reporting=True,
        )
    )
    get = respx.get("https://api.chainabuse.com/v0/reports").respond(
        json={"count": 2, "reports": [{"checked": True}, {"checked": False}]}
    )
    post = respx.post("https://api.chainabuse.com/v0/reports/batch").respond(
        201, json={"createdReports": [{"id": "r1"}], "failedReports": []}
    )
    async with e.db.session() as s:
        row = await s.scalar(q)
        for call in (off.screen(s, row), off.report(s, row, "t"), on.report(s, row, "t")):
            with pytest.raises(ChainabuseError):  # off, off, and not yet verified
                await call
        before = row.confidence
        assert (await on.screen(s, row))["count"] == 2
        assert row.confidence > before
        await review(s, row.id, approve=True, reviewer="ann")
        assert await on.report(s, row, "t") == "r1"
        phone = await s.scalar(select(IndicatorRow).where(IndicatorRow.type == "phone"))
        await review(s, phone.id, approve=True, reviewer="ann")
        with pytest.raises(ChainabuseError):
            await on.report(s, phone, "t")
    assert dict(httpx.QueryParams(get.calls[0].request.url.query))["address"] == BTC
    body = json.loads(post.calls[0].request.content)[0]
    assert body["addresses"] == [{"chain": "BTC", "address": BTC}]
    assert body["scamCategory"] == "IMPERSONATION"


async def test_templates(make_engine, chat):
    e = await make_engine()
    await seed(e, chat)
    async with e.db.session() as s:
        rep = ScamReport.model_validate((await s.scalar(select(Report))).data)
    for ident, body in templates.BODIES.items():
        text = templates.render(ident, rep)
        assert body.url in text and "Microsoft" in text and "Money lost: none" in text


async def test_stats_leave_out_simulations(make_engine, chat):
    e = await make_engine()
    await chat(e, LINES)
    async with e.db.session() as s:
        assert (await feed.public_stats(s, "T"))["conversations"] == 0
    await seed(e, chat, 2)
    async with e.db.session() as s:
        assert (await feed.public_stats(s, "T"))["conversations"] == 2
