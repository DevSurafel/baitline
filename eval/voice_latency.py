"""Voice latency benchmark: end of caller speech -> first audio of the persona's reply.

Runs the real server and pipeline over the fake phone network, in real time.

    python eval/voice_latency.py --tts piper --turns 8
    python eval/voice_latency.py --tts kokoro --llm-model qwen2.5:1.5b --turns 8
"""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import statistics
import sys
import tempfile
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).parent))
from fake_phone import FakePhone, piper_voice  # noqa: E402

from baitline.api.app import create_app  # noqa: E402
from baitline.config import Settings, content_dir  # noqa: E402
from baitline.db import Turn  # noqa: E402
from baitline.engine.conversation import Engine  # noqa: E402
from baitline.persona import Pacing, load_personas  # noqa: E402

LINES = [
    "Hello, this is Kevin from Microsoft technical support. Your computer has a virus.",
    "Please go to your computer and open the internet browser.",
    "Now download the program that is called Any Desk.",
    "What does it say on your screen now?",
    "I need the credit card number to verify your account.",
    "You have to pay for the security with a gift card.",
    "Please read me the numbers on the back of the card.",
    "Are you still there? Tell me what you can see.",
]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stt-model", default="base.en")
    ap.add_argument("--tts", default="piper", choices=["piper", "kokoro"])
    ap.add_argument("--llm-model", default="", help="empty: scripted mode")
    ap.add_argument("--llm-base-url", default="http://localhost:11434/v1")
    ap.add_argument("--turns", type=int, default=8)
    ap.add_argument(
        "--default-pacing", action="store_true", help="keep fillers and human-like delays"
    )
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--voices", default="data/piper")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        cfg = Settings(
            _env_file=None,
            database_url=f"sqlite+aiosqlite:///{tmp}/t.db",
            data_dir=Path(a.voices).resolve().parent,
            public_base_url=f"http://127.0.0.1:{a.port}",
            twilio_account_sid="ACtest", twilio_auth_token="local-test", twilio_number="+15005550101",
            provider_permissions={"twilio": "local fake phone, no real call"},
            rotate_personas=False, background_sound="none", daily_budget_usd=0,
            stt_model=a.stt_model, tts_provider=a.tts,
            llm_provider="openai_compatible" if a.llm_model else "scripted",
            llm_model=a.llm_model, llm_base_url=a.llm_base_url, voice_reply_timeout_s=60, llm_timeout_s=60,
        )  # fmt: skip
        personas = load_personas(content_dir("personas"))
        if not a.default_pacing:
            quick = Pacing(reply_delay_ms=(0, 0), filler_probability=0, hold_seconds=(0, 0))
            personas = {k: p.model_copy(update={"pacing": quick}) for k, p in personas.items()}
        from baitline.db import Database

        engine = Engine(cfg, Database(cfg.database_url), personas=personas)
        app = create_app(cfg, engine)
        app.state.twilio_api_base = "http://127.0.0.1:9"  # never contact Twilio
        server = uvicorn.Server(uvicorn.Config(app, port=a.port, log_level="error"))
        job = asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.05)
        speak = piper_voice("en_US-lessac-medium", a.voices)
        waits: list[float] = []
        async with FakePhone(
            f"http://127.0.0.1:{a.port}", cfg.public_base_url, "local-test"
        ) as phone:
            await phone.wait_quiet(1.5, 120)  # the persona says hello first
            for text in (LINES * 9)[: a.turns]:
                end = await phone.say(speak(text))
                for _ in range(1200):
                    first = phone.call.first_sound_after(end)
                    if first or phone.call.closed:
                        break
                    await asyncio.sleep(0.05)
                if first is None:
                    print("no reply to:", text)
                    break
                waits.append(first - end)
                await phone.wait_quiet(1.2, 60)
        await asyncio.sleep(1)
        async with engine.db.session() as s:
            from sqlalchemy import select

            turns = list(await s.scalars(select(Turn).order_by(Turn.idx)))
        server.should_exit = True
        await job
    for t in turns:
        print(f"  [{t.role}] {t.text}")
    waits.sort()
    result = {
        "stt": f"faster-whisper {a.stt_model} (int8, CPU)",
        "llm": a.llm_model or "none (scripted lines)",
        "tts": a.tts,
        "pacing": "default" if a.default_pacing else "off",
        "turns": len(waits),
        "median_s": round(statistics.median(waits), 2) if waits else None,
        "min_s": round(waits[0], 2) if waits else None,
        "max_s": round(waits[-1], 2) if waits else None,
        "machine": f"{platform.machine()}, {__import__('os').cpu_count()} CPU cores, no GPU",
    }
    print(json.dumps(result))
    if a.out:
        with Path(a.out).open("a") as f:
            f.write(json.dumps(result) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
