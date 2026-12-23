import json
import uuid

import pytest

from baitline.config import Settings
from baitline.db import Database
from baitline.engine.conversation import Engine, Inbound
from baitline.llm import Completion
from baitline.models import Channel
from baitline.safety.outbound import KillSwitch


@pytest.fixture(autouse=True)
def _reset_kill_switch():
    KillSwitch.engaged = False
    KillSwitch._engaged_at = float("-inf")
    yield
    KillSwitch.engaged = False
    KillSwitch._engaged_at = float("-inf")


@pytest.fixture
def make_settings(tmp_path):
    def make(**kw) -> Settings:
        base = dict(
            database_url=f"sqlite+aiosqlite:///{tmp_path}/t.db",
            data_dir=tmp_path,
            rotate_personas=False,
            admin_token="test-token-0123456789",
            max_concurrent=1000,
        )
        return Settings(_env_file=None, **{**base, **kw})

    return make


@pytest.fixture
async def make_engine(make_settings):
    made = []

    async def make(llm=None, **kw) -> Engine:
        cfg = make_settings(**kw)
        db = Database(cfg.database_url)
        await db.create()
        made.append(db)
        return Engine(cfg, db, llm=llm)

    yield make
    for db in made:
        await db.close()


class FakeLLM:
    """Returns whatever the test wants, wrapped as the JSON the engine expects."""

    name = "fake"
    requires_disclosure = False

    def __init__(self, reply):
        self.reply = reply
        self.calls = 0

    async def complete(self, messages, *, schema=None, max_tokens=160, temperature=0.8):
        self.calls += 1
        text = self.reply(messages) if callable(self.reply) else self.reply
        tactic = (
            schema["properties"]["tactic"]["enum"][0]
            if schema and "tactic" in schema.get("properties", {})
            else ""
        )
        return Completion(json.dumps({"tactic": tactic, "reply": text}), 100, 20)


@pytest.fixture
def fake_llm():
    return FakeLLM


@pytest.fixture
def chat():
    """Run several scammer lines through an engine and return the replies."""

    async def run(
        engine, lines, *, session=None, channel=Channel.SIMULATOR, provider="simulator", who="x"
    ):
        session = session or uuid.uuid4().hex
        out = []
        for line in lines:
            out.append(
                await engine.handle(Inbound(channel, provider, who, line, external_id=session))
            )
        return out

    return run
