"""Speech services behind one switch. ``whisper`` + ``kokoro``/``piper`` run fully locally."""

from __future__ import annotations

from typing import Any

from baitline.config import Settings
from baitline.persona import Persona


def _key(value: Any, name: str) -> str:
    if value is None:
        raise ValueError(f"{name} is not set")
    return value.get_secret_value()


def make_stt(s: Settings) -> Any:
    if s.stt_provider == "whisper":
        from pipecat.services.whisper.stt import WhisperSTTService

        return WhisperSTTService(
            device="auto",
            compute_type="int8",
            settings=WhisperSTTService.Settings(model=s.stt_model),
        )
    if s.stt_provider == "deepgram":
        from pipecat.services.deepgram.stt import DeepgramSTTService

        return DeepgramSTTService(api_key=_key(s.deepgram_api_key, "BAITLINE_DEEPGRAM_API_KEY"))
    from pipecat.services.openai.stt import OpenAISTTService

    return OpenAISTTService(api_key=_key(s.openai_api_key, "BAITLINE_OPENAI_API_KEY"))


def make_tts(s: Settings, persona: Persona) -> Any:
    v = persona.voice
    if s.tts_provider == "kokoro":
        from pipecat.services.kokoro.tts import KokoroTTSService

        return KokoroTTSService(settings=KokoroTTSService.Settings(voice=v.kokoro))
    if s.tts_provider == "piper":
        from pipecat.services.piper.tts import PiperTTSService

        folder = s.data_dir / "piper"
        folder.mkdir(parents=True, exist_ok=True)
        return PiperTTSService(
            download_dir=folder, settings=PiperTTSService.Settings(voice=v.piper)
        )
    if s.tts_provider == "deepgram":
        from pipecat.services.deepgram.tts import DeepgramTTSService

        return DeepgramTTSService(
            api_key=_key(s.deepgram_api_key, "BAITLINE_DEEPGRAM_API_KEY"),
            settings=DeepgramTTSService.Settings(voice=v.deepgram),
        )
    if s.tts_provider == "elevenlabs":
        from pipecat.services.elevenlabs.tts import ElevenLabsTTSService

        if not v.elevenlabs:
            raise ValueError(f"persona {persona.id!r} has no ElevenLabs voice id")
        return ElevenLabsTTSService(
            api_key=_key(s.elevenlabs_api_key, "BAITLINE_ELEVENLABS_API_KEY"),
            settings=ElevenLabsTTSService.Settings(voice=v.elevenlabs),
        )
    from pipecat.services.openai.tts import OpenAITTSService

    return OpenAITTSService(
        api_key=_key(s.openai_api_key, "BAITLINE_OPENAI_API_KEY"),
        settings=OpenAITTSService.Settings(voice=v.openai),
    )
