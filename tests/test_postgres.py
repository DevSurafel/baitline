"""Runs only when BAITLINE_TEST_POSTGRES points at an empty database."""

import os

import pytest

from baitline.db import Base, Database
from baitline.engine.conversation import Engine
from baitline.intel.cluster import campaigns
from baitline.models import Channel
from baitline.sharing import feed

URL = os.environ.get("BAITLINE_TEST_POSTGRES")
pytestmark = pytest.mark.skipif(not URL, reason="no PostgreSQL configured")


async def test_whole_flow_on_postgres(make_settings, chat):
    db = Database(URL)
    async with db.engine.begin() as c:
        await c.run_sync(Base.metadata.drop_all)
    await db.create()
    e = Engine(make_settings(database_url=URL), db)
    for i in range(2):
        out = await chat(
            e,
            [
                "Microsoft support, your computer has a virus.",
                "Call 212 555 0143 or go to www.fix-pc.example",
            ],
            channel=Channel.SMS,
            provider="twilio",
            who=f"+1202555010{i}",
        )
        assert all(out)
    assert await e.kill_all(True, "t") == 2
    async with db.session() as s:
        assert (await feed.public_stats(s, "T"))["conversations"] == 2
        assert len(await campaigns(s, backend="hashing", model="")) == 1
    await db.close()
