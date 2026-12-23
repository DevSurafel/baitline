"""Voice. The first tests need only the voice extra. The end-to-end tests download open models and
run a real call over a fake phone network; switch them on with BAITLINE_VOICE_E2E=1."""

import asyncio
import os
import sys
import time
from pathlib import Path

import pytest
from sqlalchemy import select

pytest.importorskip("pipecat")
sys.path.insert(0, str(Path(__file__).parent.parent / "eval"))

from baitline.db import Conversation, Database, Turn
from baitline.engine.conversation import Engine, Inbound
from baitline.models import Channel, Role

pytestmark = pytest.mark.voice
E2E = pytest.mark.skipif(
    not os.environ.get("BAITLINE_VOICE_E2E"), reason="set BAITLINE_VOICE_E2E=1"
)


def test_ambience_is_generated_and_quiet():
    import numpy as np

    from baitline.voice.ambience import SECONDS, render

    for kind in ("kitchen", "office", "clock"):
        x = render(kind, 8000)
        assert len(x) == SECONDS * 8000 and 0 < np.abs(x).max() <= 32767 * 0.51


async def test_brain_speaks_only_gated_text(make_engine, fake_llm):
    from pipecat.frames.frames import LLMContextFrame, TTSSpeakFrame
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.tests.utils import SleepFrame, run_test

    from baitline.persona import Pacing
    from baitline.voice.pipeline import Brain

    e = await make_engine(llm=fake_llm("You're an idiot, my card is 4539 1488 0343 6467"))
    persona = e.personas["margaret"].model_copy(
        update={"pacing": Pacing(reply_delay_ms=(0, 0), filler_probability=0)}
    )
    call = Inbound(Channel.VOICE, "local", "+1", "", external_id="c1", persona_id="margaret")
    import random

    brain = Brain(e, call, persona, random.Random(1))
    ctx = LLMContext([{"role": "user", "content": "Hello, this is Microsoft, you have a virus."}])
    down, _ = await run_test(brain, frames_to_send=[LLMContextFrame(ctx), SleepFrame(1.0)])
    said = [f.text for f in down if isinstance(f, TTSSpeakFrame)]
    assert len(said) == 1 and "idiot" not in said[0] and "4539" not in said[0]


async def test_slow_model_gets_a_vetted_line(make_engine):
    class Slow:
        name = "slow"
        requires_disclosure = False

        async def complete(self, *a, **k):
            await asyncio.sleep(5)

    e = await make_engine(llm=Slow(), voice_reply_timeout_s=0.2)
    t = time.monotonic()
    r = await e.handle(
        Inbound(Channel.VOICE, "local", "+1", "Hello, Microsoft here.", external_id="c")
    )
    assert r.text and time.monotonic() - t < 2


def test_provider_errors_are_clear(make_settings):
    from baitline.voice.providers import make_stt, make_tts

    with pytest.raises(ValueError, match="DEEPGRAM"):
        make_stt(make_settings(stt_provider="deepgram"))
    from baitline.config import content_dir
    from baitline.persona import load_personas

    with pytest.raises(ValueError, match="voice id"):
        make_tts(
            make_settings(tts_provider="elevenlabs"), load_personas(content_dir("personas"))["dave"]
        )


def test_cloud_services_can_be_built(make_settings):
    """Construction only: these have not been tried against the live services."""
    from baitline.config import content_dir
    from baitline.persona import load_personas
    from baitline.voice.providers import make_stt, make_tts

    p = load_personas(content_dir("personas"))["margaret"]
    for name in ("deepgram", "openai"):
        s = make_settings(
            stt_provider=name, tts_provider=name, deepgram_api_key="x", openai_api_key="x"
        )
        assert make_stt(s) and make_tts(s, p)


@pytest.fixture
async def phone_server(make_settings, tmp_path):
    import uvicorn

    from baitline.api.app import create_app
    from baitline.persona import Pacing, load_personas

    models = Path(os.environ.get("BAITLINE_VOICE_MODELS", "data")).resolve()
    running = []

    async def start(port, **kw):
        cfg = make_settings(
            **{
                **dict(
                    public_base_url=f"http://127.0.0.1:{port}", twilio_account_sid="ACtest",
                    twilio_auth_token="local-test", twilio_number="+1", tts_provider="piper",
                    provider_permissions={"twilio": "local test"}, background_sound="none",
                ),
                **kw,
            }
        )  # fmt: skip
        (tmp_path / "piper").symlink_to(models / "piper")
        quick = Pacing(reply_delay_ms=(0, 0), filler_probability=0, hold_seconds=(0, 0))
        ps = {
            k: p.model_copy(update={"pacing": quick})
            for k, p in load_personas(cfg.personas_path).items()
        }
        engine = Engine(cfg, Database(cfg.database_url), personas=ps)
        app = create_app(cfg, engine)
        app.state.twilio_api_base = "http://127.0.0.1:9"
        server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
        job = asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.05)
        running.append((server, job))
        return app, engine, f"http://127.0.0.1:{port}"

    yield start
    for server, job in running:
        server.should_exit = True
        await job


async def _turns(engine):
    async with engine.db.session() as s:
        return list(await s.scalars(select(Turn).order_by(Turn.idx)))


@E2E
async def test_call_barge_in_recording_and_clip(phone_server, tmp_path):
    from fake_phone import FakePhone, piper_voice

    from baitline.highlights import render

    _, engine, base = await phone_server(
        8771, store_audio=True, jurisdiction="US-FEDERAL", legal_checklist_confirmed=True
    )
    speak = piper_voice("en_US-lessac-medium", str(tmp_path / "piper"))
    async with FakePhone(base, base, "local-test") as p:
        await p.wait_quiet(1.2, 60)
        await p.say(speak("Hello, this is Microsoft technical support. Your computer has a virus."))
        while not p.call.first_sound_after(p.call.said_at[-1][1]):
            await asyncio.sleep(0.02)
        await asyncio.sleep(0.4)
        await p.say(speak("Listen to me now, please, and open the browser on your computer."))
        await asyncio.sleep(0.5)
        assert p.call.clears, "barge-in must clear the audio already queued at the provider"
        await p.wait_quiet(1.2, 30)
    await asyncio.sleep(1.5)
    turns = await _turns(engine)
    assert any(t.meta.get("interrupted") for t in turns if t.role == Role.PERSONA)
    async with engine.db.session() as s:
        c = await s.scalar(select(Conversation))
    assert c.status == "ended" and c.end_reason == "hangup"
    assert c.recording_path and Path(c.recording_path).stat().st_size > 50_000
    timed = [t for t in turns if "t1" in t.meta and t.meta["t1"] > t.meta["t0"]]
    assert {t.role for t in timed} == {Role.SCAMMER, Role.PERSONA}
    lines = render.prepare(timed, 0, 99, [])
    assert (
        render.call_mp4(Path(c.recording_path), lines, tmp_path / "x.mp4").stat().st_size > 10_000
    )


@E2E
async def test_kill_switch_cuts_a_live_call(phone_server):
    from fake_phone import FakePhone

    _, engine, base = await phone_server(8772)
    async with FakePhone(base, base, "local-test") as p:
        while not p.call.frames:
            await asyncio.sleep(0.05)
        t = time.monotonic()
        await engine.kill_all(True, "test")
        while not p.call.closed and time.monotonic() - t < 10:
            await asyncio.sleep(0.02)
        assert p.call.closed and time.monotonic() - t < 2


@E2E
async def test_telnyx_call(phone_server, tmp_path):
    from fake_phone import FakePhone, piper_voice

    from baitline.api.webhooks import _issue

    app, engine, base = await phone_server(
        8773, telnyx_api_key="K", telnyx_public_key="x", telnyx_number="+1"
    )
    token = _issue(app, {"call_id": "v3:test", "from": "+15005550100", "provider": "telnyx"})
    speak = piper_voice("en_US-lessac-medium", str(tmp_path / "piper"))
    async with FakePhone(base, base, "", telnyx_stream_url=f"{base}/ws/telnyx?token={token}") as p:
        await p.wait_quiet(1.2, 60)
        end = await p.say(speak("Hello, this is Microsoft technical support."))
        while not p.call.first_sound_after(end) and time.monotonic() - end < 15:
            await asyncio.sleep(0.05)
    turns = await _turns(engine)
    assert "automated AI assistant" in turns[1].text  # no Telnyx permission, so it discloses
    assert "microsoft" in turns[2].text.lower() and turns[3].role == Role.PERSONA
