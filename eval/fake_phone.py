"""A pretend phone network: speaks Twilio's and Telnyx's media-stream protocols to a local server.

It lets the real voice pipeline run end to end with no account, number or scammer. Message formats:
https://www.twilio.com/docs/voice/media-streams/websocket-messages
https://developers.telnyx.com/docs/voice/programmable-voice/media-streaming
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import time
import uuid
from dataclasses import dataclass, field

import httpx
import numpy as np
import websockets
from pipecat.audio import g711

RATE = 8000
FRAME = 160  # 20 ms


def to_ulaw(pcm: np.ndarray) -> bytes:
    return g711.pcm_to_ulaw(pcm.astype(np.int16).tobytes())


def from_ulaw(data: bytes) -> np.ndarray:
    return np.frombuffer(g711.ulaw_to_pcm(data), np.int16)


def twilio_signature(token: str, url: str, form: dict[str, str]) -> str:
    import hashlib
    import hmac

    payload = url + "".join(k + form[k] for k in sorted(form))
    return base64.b64encode(
        hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()
    ).decode()


@dataclass
class Call:
    """What came back: arrival time and samples of every audio frame, plus "clear" events."""

    frames: list[tuple[float, np.ndarray]] = field(default_factory=list)
    clears: list[float] = field(default_factory=list)
    said_at: list[tuple[float, float]] = field(default_factory=list)
    closed: bool = False

    def first_sound_after(self, t: float, level: float = 250.0) -> float | None:
        for at, pcm in self.frames:
            if at > t and np.sqrt(np.mean(pcm.astype(float) ** 2)) > level:
                return at
        return None

    def quiet_for(self, seconds: float, level: float = 250.0) -> bool:
        now = time.monotonic()
        loud = [at for at, p in self.frames if np.sqrt(np.mean(p.astype(float) ** 2)) > level]
        return bool(loud) and now - loud[-1] > seconds


class FakePhone:
    def __init__(self, base: str, public: str, auth_token: str, telnyx_stream_url: str = ""):
        self.base, self.public, self.token = base, public, auth_token
        self.telnyx_url = telnyx_stream_url  # the stream_url our server sent to Telnyx
        self.call = Call()
        self._queue: asyncio.Queue[tuple[np.ndarray, asyncio.Future]] = asyncio.Queue()

    async def _telnyx(self) -> FakePhone:
        path = self.telnyx_url.split("/ws/telnyx", 1)[1]
        self.ws = await websockets.connect(self.base.replace("http", "ws", 1) + "/ws/telnyx" + path)
        self.stream = uuid.uuid4().hex
        await self.ws.send(json.dumps({"event": "connected", "version": "1.0.0"}))
        start = {
            "call_control_id": "v3:test",
            "media_format": {"encoding": "PCMU", "sample_rate": 8000, "channels": 1},
        }
        msg = {"event": "start", "sequence_number": "1", "start": start, "stream_id": self.stream}
        await self.ws.send(json.dumps(msg))
        self._jobs = [asyncio.create_task(self._send()), asyncio.create_task(self._recv())]
        return self

    async def __aenter__(self) -> FakePhone:
        if self.telnyx_url:
            return await self._telnyx()
        sid = "CA" + uuid.uuid4().hex
        form = {"CallSid": sid, "From": "+15005550100", "To": "+15005550101"}
        path = "/webhooks/twilio/voice"
        sig = twilio_signature(self.token, self.public + path, form)
        async with httpx.AsyncClient() as c:
            r = await c.post(self.base + path, data=form, headers={"X-Twilio-Signature": sig})
        m = re.search(r'name="token" value="([^"]+)"', r.text)
        if not m:
            raise RuntimeError(f"the server did not answer: {r.status_code} {r.text}")
        self.ws = await websockets.connect(self.base.replace("http", "ws", 1) + "/ws/twilio")
        self.stream = "MZ" + uuid.uuid4().hex
        await self.ws.send(
            json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"})
        )
        await self.ws.send(
            json.dumps(
                {
                    "event": "start",
                    "sequenceNumber": "1",
                    "streamSid": self.stream,
                    "start": {
                        "accountSid": "ACtest",
                        "streamSid": self.stream,
                        "callSid": sid,
                        "tracks": ["inbound"],
                        "mediaFormat": {
                            "encoding": "audio/x-mulaw",
                            "sampleRate": 8000,
                            "channels": 1,
                        },
                        "customParameters": {"token": m[1]},
                    },
                }
            )
        )
        self._jobs = [asyncio.create_task(self._send()), asyncio.create_task(self._recv())]
        return self

    async def __aexit__(self, *_: object) -> None:
        for j in self._jobs:
            j.cancel()
        await asyncio.gather(*self._jobs, return_exceptions=True)
        await self.ws.close()

    async def _send(self) -> None:
        """Stream 20 ms frames in real time, silence when nobody is talking."""
        start, n, current, pos, done, began = time.monotonic(), 0, None, 0, None, 0.0
        while True:
            if current is None and not self._queue.empty():
                current, done = self._queue.get_nowait()
                pos, began = 0, time.monotonic()
            chunk = np.zeros(FRAME, np.int16)
            if current is not None:
                part = current[pos : pos + FRAME]
                chunk[: len(part)] = part
                pos += FRAME
            msg = {
                "event": "media",
                "streamSid": self.stream,
                "media": {
                    "track": "inbound",
                    "chunk": str(n),
                    "timestamp": str(n * 20),
                    "payload": base64.b64encode(to_ulaw(chunk)).decode(),
                },
            }
            await self.ws.send(json.dumps(msg))
            if current is not None and pos >= len(current):
                end = time.monotonic()
                self.call.said_at.append((began, end))
                done.set_result(end)  # type: ignore[union-attr]
                current = None
            n += 1
            await asyncio.sleep(max(0.0, start + n * 0.02 - time.monotonic()))

    async def _recv(self) -> None:
        try:
            async for raw in self.ws:
                m = json.loads(raw)
                if m["event"] == "media":
                    pcm = from_ulaw(base64.b64decode(m["media"]["payload"]))
                    self.call.frames.append((time.monotonic(), pcm))
                elif m["event"] == "clear":
                    self.call.clears.append(time.monotonic())
        finally:
            self.call.closed = True

    async def say(self, pcm: np.ndarray) -> float:
        """Speak; returns the moment the last sample was sent."""
        fut = asyncio.get_running_loop().create_future()
        await self._queue.put((trim(pcm), fut))
        await asyncio.wait([fut, *self._jobs], return_when=asyncio.FIRST_COMPLETED)
        if not fut.done():
            raise RuntimeError("the call ended while speaking")
        return fut.result()

    async def wait_quiet(self, seconds: float = 1.2, limit: float = 60) -> None:
        end = time.monotonic() + limit
        while time.monotonic() < end and not self.call.closed:
            if self.call.quiet_for(seconds):
                return
            await asyncio.sleep(0.05)


def trim(pcm: np.ndarray, level: int = 300) -> np.ndarray:
    """Cut silence at the ends, so "end of speech" means the last audible sound."""
    loud = np.flatnonzero(np.abs(pcm) > level)
    return pcm[loud[0] : loud[-1] + 1] if len(loud) else pcm


def piper_voice(name: str, folder: str):  # type: ignore[no-untyped-def]
    """A caller voice from Piper, returned as a text -> 8 kHz samples function."""
    from pathlib import Path

    from piper import PiperVoice
    from piper.download_voices import download_voice
    from scipy.signal import resample_poly

    path = Path(folder) / f"{name}.onnx"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        download_voice(name, path.parent)
    voice = PiperVoice.load(path)

    def speak(text: str) -> np.ndarray:
        chunks = list(voice.synthesize(text))
        pcm = np.concatenate([np.frombuffer(c.audio_int16_bytes, np.int16) for c in chunks])
        out = resample_poly(pcm.astype(float), RATE, chunks[0].sample_rate)
        return np.clip(out, -32768, 32767).astype(np.int16)

    return speak
