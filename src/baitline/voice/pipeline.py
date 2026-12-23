"""One phone call: transport -> speech-to-text -> engine -> text-to-speech -> transport."""

from __future__ import annotations

import asyncio
import logging
import random
import time
import wave
from typing import Any

from pipecat.audio.mixers.soundfile_mixer import SoundfileMixer
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    EndWorkerFrame,
    Frame,
    InterruptionFrame,
    LLMContextFrame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.serializers.base_serializer import FrameSerializer
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
from pipecat.workers.runner import WorkerRunner
from sqlalchemy import select

from baitline.costs import add_cost
from baitline.db import Conversation, Turn
from baitline.engine.conversation import Engine, Inbound, Reply
from baitline.models import Channel, Role
from baitline.persona import Persona
from baitline.safety.outbound import KillSwitch, OutboundBlocked
from baitline.voice.ambience import ambience_file
from baitline.voice.providers import make_stt, make_tts

log = logging.getLogger("baitline.voice")
PHONE_RATE = 8000


class Brain(FrameProcessor):
    """Sits where a language model would. Speaks only text that passed the engine's gate."""

    def __init__(self, engine: Engine, call: Inbound, persona: Persona, rng: random.Random):
        super().__init__()
        self.engine, self.call, self.persona, self.rng = engine, call, persona, rng
        self.conv_id: str | None = None
        self.chars = 0
        self.started = time.monotonic()
        self.hold_until = 0.0
        self.recording_from: float | None = None
        self._job: Any = None
        self._span: float | None = None
        self._speech_from: float | None = None
        self._speaking = False

    async def greet(self) -> None:
        if notice := self.engine.settings.recording_notice.strip():
            await self._say(notice)
        self.call.text = ""
        await self._speak(await self.engine.call_connected(self.call))

    async def _say(self, text: str) -> None:
        self.chars += len(text)
        await self.push_frame(TTSSpeakFrame(text, append_to_context=False))

    async def _speak(self, reply: Reply | None) -> None:
        if reply is None:
            await self.push_frame(EndWorkerFrame())
            return
        self.conv_id = reply.conversation_id
        try:
            reply.permit.redeem(Channel.VOICE)
        except OutboundBlocked as e:
            log.warning("not spoken: %s", e)
            return
        await self._say(reply.permit.text)
        if reply.hold_s:
            self.hold_until = time.monotonic() + reply.hold_s
        if reply.ends:
            await self.push_frame(EndWorkerFrame())

    async def _think(self, text: str) -> None:
        pace = self.persona.pacing
        await asyncio.sleep(self.rng.uniform(*pace.reply_delay_ms) / 1000)
        if (wait := self.hold_until - time.monotonic()) > 0:
            await asyncio.sleep(wait)  # "Hold on, dear": the room sounds keep playing
        elif self.rng.random() < pace.filler_probability:
            # Fixed, pre-written noises that also hide the model's thinking time.
            await self._say(self.rng.choice(pace.fillers))
        i = Inbound(
            Channel.VOICE,
            self.call.provider,
            self.call.counterpart,
            text,
            external_id=self.call.external_id,
            persona_id=self.persona.id,
            meta=self._offsets(self._speech_from),
        )
        await self._speak(await self.engine.handle(i))

    def _offsets(self, begin: float | None) -> dict[str, float]:
        if self.recording_from is None or begin is None:
            return {}
        now = time.monotonic()
        return {
            "t0": round(begin - self.recording_from, 2),
            "t1": round(now - self.recording_from, 2),
        }

    async def _mark_persona(self, begin: float | None, interrupted: bool) -> None:
        """Note when the last persona turn was heard, for redaction and clips."""
        meta: dict[str, Any] = dict(self._offsets(begin))
        if interrupted:
            meta["interrupted"] = True
        if not meta or self.conv_id is None:
            return
        async with self.engine.db.session() as s:
            turn = await s.scalar(
                select(Turn)
                .where(Turn.conversation_id == self.conv_id, Turn.role == Role.PERSONA)
                .order_by(Turn.idx.desc())
                .limit(1)
            )
            if turn is not None:
                if "t0" in turn.meta:
                    meta["t0"] = turn.meta["t0"]
                turn.meta = {**turn.meta, **meta}

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            text = _last_user_text(frame.context)
            if text:
                await self._cancel_job()
                self._job = self.create_task(self._think(text))
            return
        if isinstance(frame, UserStartedSpeakingFrame):
            self._speech_from = time.monotonic()
        elif isinstance(frame, InterruptionFrame):
            await self._cancel_job()
            if self._speaking:
                await self._mark_persona(self._span, True)
                self._speaking = False
        elif isinstance(frame, BotStartedSpeakingFrame) and direction is FrameDirection.UPSTREAM:
            self._span, self._speaking = time.monotonic(), True
        elif isinstance(frame, BotStoppedSpeakingFrame) and direction is FrameDirection.UPSTREAM:
            if self._speaking:
                await self._mark_persona(self._span, False)
            self._speaking = False
        await self.push_frame(frame, direction)

    async def _cancel_job(self) -> None:
        if self._job is not None and not self._job.done():
            await self.cancel_task(self._job)
        self._job = None

    async def cleanup(self) -> None:
        await self._cancel_job()
        await super().cleanup()


def _last_user_text(context: LLMContext) -> str:
    """Everything said since the last assistant message (the engine keeps the real history)."""
    parts: list[str] = []
    for m in context.get_messages():
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        content = m.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts += [c.get("text", "") for c in content if isinstance(c, dict)]
    text = " ".join(p.strip() for p in parts if p.strip())
    context.set_messages([])
    return text


async def run_call(
    engine: Engine,
    websocket: Any,
    serializer: FrameSerializer,
    call: Inbound,
    persona: Persona,
) -> str | None:
    """Run one call until someone hangs up, a limit is hit, or the kill switch is pressed."""
    s = engine.settings
    mixer = None
    if s.background_sound != "none":
        path = await asyncio.to_thread(ambience_file, s.data_dir, s.background_sound, PHONE_RATE)
        mixer = SoundfileMixer(
            sound_files={"room": str(path)}, default_sound="room", volume=s.background_volume
        )
    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_out_mixer=mixer,
            serializer=serializer,
        ),
    )
    context = LLMContext()
    pair = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=0.2)),
        ),
    )
    rng = random.Random()
    brain = Brain(engine, call, persona, rng)
    parts: list[FrameProcessor] = [
        transport.input(),
        make_stt(s),
        pair.user(),
        brain,
        make_tts(s, persona),
        transport.output(),
    ]
    recorder: AudioBufferProcessor | None = None
    if s.store_audio:
        recorder = AudioBufferProcessor(num_channels=2, sample_rate=PHONE_RATE)
        parts.append(recorder)
    worker = PipelineWorker(
        Pipeline(parts),
        params=PipelineParams(audio_in_sample_rate=16000, audio_out_sample_rate=PHONE_RATE),
        idle_timeout_secs=60,
        enable_rtvi=False,
    )
    audio: list[bytes] = []
    if recorder is not None:

        @recorder.event_handler("on_audio_data")
        async def _on_audio(_: Any, data: bytes, rate: int, channels: int) -> None:
            audio.append(data)

    @transport.event_handler("on_client_connected")
    async def _connected(*_: Any) -> None:
        if recorder is not None:
            await recorder.start_recording()
            brain.recording_from = time.monotonic()
        await brain.greet()

    @transport.event_handler("on_client_disconnected")
    async def _gone(*_: Any) -> None:
        await worker.cancel(reason="hangup")

    async def _watchdog() -> None:
        deadline = time.monotonic() + s.max_duration_s + 60
        tick = 0
        while True:
            await asyncio.sleep(0.25)
            tick += 1
            if KillSwitch.engaged:
                await worker.cancel(reason="kill switch")
                return
            if brain.conv_id and tick % 4 == 0:
                async with engine.db.session() as db:
                    conv = await db.get(Conversation, brain.conv_id)
                    if conv and conv.end_reason == "operator":
                        await worker.cancel(reason="operator")
                        return
            if time.monotonic() > deadline:
                await worker.cancel(reason="max duration")
                return

    watch = asyncio.create_task(_watchdog())
    try:
        runner = WorkerRunner(handle_sigint=False)
        await runner.add_workers(worker)
        await runner.run()
    finally:
        watch.cancel()
        minutes = (time.monotonic() - brain.started) / 60
        if brain.conv_id:
            await engine.end(brain.conv_id, "hangup")
            async with engine.db.session() as db:
                await add_cost(
                    db,
                    brain.conv_id,
                    call.provider,
                    "minutes",
                    minutes,
                    minutes * s.telephony_usd_per_min,
                )
                await add_cost(
                    db,
                    brain.conv_id,
                    s.stt_provider,
                    "stt_minutes",
                    minutes,
                    minutes * s.stt_usd_per_min,
                )
                await add_cost(
                    db,
                    brain.conv_id,
                    s.tts_provider,
                    "tts_chars",
                    brain.chars,
                    brain.chars * s.tts_usd_per_mchar / 1e6,
                )
                if audio:
                    folder = s.data_dir / "recordings"
                    folder.mkdir(parents=True, exist_ok=True)
                    path = folder / f"{brain.conv_id}.wav"
                    await asyncio.to_thread(_write_wav, path, b"".join(audio))
                    conv = await db.get(Conversation, brain.conv_id)
                    if conv is not None:
                        conv.recording_path = str(path)
    return brain.conv_id


def _write_wav(path: Any, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)  # left: caller, right: persona
        f.setsampwidth(2)
        f.setframerate(PHONE_RATE)
        f.writeframes(pcm)
