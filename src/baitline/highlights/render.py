"""Shareable clips: chat pictures (PNG) and captioned audio (MP4), redacted by construction."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import textwrap
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

from baitline.config import Settings
from baitline.db import Conversation, Turn
from baitline.highlights.redact import MASK, leaks, redact
from baitline.models import Channel, Role

if TYPE_CHECKING:
    import numpy as np  # installed with the voice extra, and only needed for video clips

WATERMARK = "Recorded by a Baitline AI decoy"
WATERMARK_SIM = "Simulated conversation, made with Baitline"
MAX_CLIP_S = 90


class ClipRefused(RuntimeError):
    """The clip would break a rule, so it is not made."""


@dataclass
class Line:
    role: str
    text: str
    masked: bool
    t0: float | None
    t1: float | None


def check_allowed(conv: Conversation, settings: Settings, *, audio: bool) -> None:
    if not settings.legal_checklist_confirmed:
        raise ClipRefused("confirm the legal checklist first (docs/LEGAL.md)")
    if audio and not settings.store_audio:
        raise ClipRefused("audio recording is not enabled")
    if conv.human_review != "scam":
        raise ClipRefused("a person must first review this conversation and mark it as a scam")


def prepare(
    turns: Sequence[Turn], start: int, end: int, values: Sequence[str], **kw: object
) -> list[Line]:
    out = []
    for t in turns:
        if not start <= t.idx <= end or t.role == Role.EVENT:
            continue
        clean = redact(t.text, indicators=values, mask_names=t.role == Role.SCAMMER, **kw)  # type: ignore[arg-type]
        if found := leaks(clean, values):
            raise ClipRefused(f"{len(found)} detail(s) could not be removed from turn {t.idx}")
        plain = " ".join(t.text.replace("\u2019", "'").split())
        out.append(
            Line(
                t.role,
                clean,
                " ".join(clean.split()) != plain,
                t.meta.get("t0"),
                t.meta.get("t1"),
            )
        )
    if not out:
        raise ClipRefused("nothing to show")
    return out


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size)


def chat_png(lines: Sequence[Line], path: Path, *, title: str, simulated: bool = False) -> Path:
    width, pad, size = 1080, 48, 34
    font, small, head = _font(size), _font(24), _font(38, True)
    blocks = [(ln, textwrap.wrap(ln.text, 42) or [""]) for ln in lines]
    line_h = 46
    height = 150 + sum(len(w) * line_h + 84 for _, w in blocks) + 90
    img = Image.new("RGB", (width, height), "#e8edf0")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, width, 110), fill="#17263a")
    d.text((pad, 32), title, font=head, fill="#ffffff")
    y = 150
    for ln, wrapped in blocks:
        ours = ln.role == Role.PERSONA
        w = int(max(d.textlength(x, font=font) for x in wrapped)) + 56
        h = len(wrapped) * line_h + 32
        x = width - pad - w if ours else pad
        d.rounded_rectangle((x, y, x + w, y + h), 26, fill="#f6c933" if ours else "#ffffff")
        for i, row in enumerate(wrapped):
            d.text((x + 28, y + 14 + i * line_h), row, font=font, fill="#17263a")
        y += h + 52
    d.text(
        (pad, height - 58), WATERMARK_SIM if simulated else WATERMARK, font=small, fill="#506078"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def _ts(sec: float) -> str:
    cs = max(0, round(sec * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _ass(lines: Sequence[Line], offset: float, length: float, watermark: str) -> str:
    head = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: persona,DejaVu Sans,62,&H0033C9F6,&H0070806F,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,5,90,90,40,1\n"
        "Style: scammer,DejaVu Sans,62,&H00FFFFFF,&H00808080,&H00101010,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,5,90,90,40,1\n"
        "Style: mark,DejaVu Sans,34,&H00C8D0CA,&H00C8D0CA,&H00101010,&H00000000,0,0,0,0,100,100,0,0,1,0,0,2,60,60,90,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    rows = [f"Dialogue: 0,{_ts(0)},{_ts(length)},mark,,0,0,0,,{watermark}"]
    for ln in lines:
        assert ln.t0 is not None and ln.t1 is not None
        a, b = ln.t0 - offset, ln.t1 - offset
        words = ln.text.replace("{", "(").replace("}", ")").replace("\\", "/").split()
        step = max(1, round((b - a) * 100 / max(1, len(words))))
        karaoke = "".join(f"{{\\k{step}}}{w} " for w in words).strip()
        who = "persona" if ln.role == Role.PERSONA else "scammer"
        label = "DECOY" if who == "persona" else "CALLER"
        rows.append(
            f"Dialogue: 1,{_ts(a)},{_ts(b + 0.3)},{who},,0,0,0,,{{\\fs34}}{label}{{\\fs62}}\\N\\N{karaoke}"
        )
    return head + "\n".join(rows) + "\n"


def safe_audio(
    pcm: np.ndarray, rate: int, lines: Sequence[Line], offset: float, length: float
) -> tuple[np.ndarray, np.ndarray]:
    """Return (caller, persona) tracks holding only speech we know is clean.

    This is an allow-list: everything starts silent, and only turns with timing and with nothing
    redacted are copied in. A redacted turn becomes a beep for its whole length.
    """
    import numpy as np

    n = int(length * rate)
    caller, persona = np.zeros(n, np.int16), np.zeros(n, np.int16)
    for ln in lines:
        assert ln.t0 is not None and ln.t1 is not None
        a, b = int((ln.t0 - offset) * rate), min(n, int((ln.t1 - offset) * rate))
        src = int(ln.t0 * rate)
        target = persona if ln.role == Role.PERSONA else caller
        chunk = pcm[src : src + (b - a), 1 if ln.role == Role.PERSONA else 0]
        if ln.masked:
            t = np.arange(b - a) / rate
            beep = np.zeros(b - a)
            m = min(len(beep), int(rate * 0.6))
            beep[:m] = np.sin(2 * np.pi * 1000 * t[:m]) * 4000
            target[a:b] = beep.astype(np.int16)
        else:
            target[a : a + len(chunk)] = chunk
    # When both speak at once, one track could carry the other's redacted words: silence both.
    for ln in lines:
        if ln.masked:
            assert ln.t0 is not None and ln.t1 is not None
            a, b = int((ln.t0 - offset) * rate), min(n, int((ln.t1 - offset) * rate))
            (caller if ln.role == Role.PERSONA else persona)[a:b] = 0
    return caller, persona


def _save(path: Path, data: np.ndarray, rate: int) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(data.tobytes())


def call_mp4(
    recording: Path,
    lines: Sequence[Line],
    path: Path,
    *,
    pitch: float = 0.82,
    simulated: bool = False,
) -> Path:
    if not shutil.which("ffmpeg"):
        raise ClipRefused("ffmpeg is not installed")
    try:
        import numpy as np
    except ImportError:
        raise ClipRefused("video clips need the voice extra") from None
    if any(ln.t0 is None or ln.t1 is None or ln.t1 <= ln.t0 for ln in lines):
        raise ClipRefused("some turns have no timing, so their audio cannot be redacted safely")
    offset = min(ln.t0 for ln in lines if ln.t0 is not None)
    length = max(ln.t1 for ln in lines if ln.t1 is not None) - offset + 0.5
    if length > MAX_CLIP_S:
        raise ClipRefused(f"clip is {length:.0f} s long; the limit is {MAX_CLIP_S} s")
    with wave.open(str(recording), "rb") as f:
        if f.getnchannels() != 2:
            raise ClipRefused("the recording must have separate caller and persona tracks")
        rate = f.getframerate()
        pcm = np.frombuffer(f.readframes(f.getnframes()), np.int16).reshape(-1, 2)
    caller, persona = safe_audio(pcm, rate, lines, offset, length)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        _save(t / "caller.wav", caller, rate)
        _save(t / "persona.wav", persona, rate)
        (t / "c.ass").write_text(
            _ass(lines, offset, length, WATERMARK_SIM if simulated else WATERMARK), "utf-8"
        )
        # Lower pitch without changing speed: resample, then correct the tempo.
        graph = (
            f"[0:a]asetrate={rate}*{pitch},aresample=44100,atempo={1 / pitch:.5f}[c];"
            f"[1:a]aresample=44100[p];[c][p]amix=inputs=2:normalize=0,asplit=2[a][w];"
            f"[w]showwaves=s=1080x260:mode=cline:rate=25:colors=0xF6C933[wave];"
            f"color=c=0x17263A:s=1080x1920:r=25:d={length:.2f}[bg];"
            f"[bg][wave]overlay=0:1380:shortest=0[v0];[v0]ass=c.ass[v]"
        )
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error", "-i", "caller.wav", "-i", "persona.wav",
            "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-t", f"{length:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-movflags", "+faststart", str(path.resolve()),
        ]  # fmt: skip
        r = subprocess.run(cmd, cwd=t, capture_output=True, text=True, timeout=300)  # noqa: S603
        if r.returncode:
            raise ClipRefused(f"ffmpeg failed: {r.stderr[-300:]}")
    return path


def is_simulated(conv: Conversation) -> bool:
    return conv.channel == Channel.SIMULATOR or conv.provider in ("simulator", "local")


__all__ = ["MASK", "ClipRefused", "Line", "call_mp4", "chat_png", "check_allowed", "prepare"]
