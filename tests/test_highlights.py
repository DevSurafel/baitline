import shutil
import subprocess
import wave

import numpy as np
import pytest

from baitline.canary import make_wallet
from baitline.db import Conversation, Turn
from baitline.highlights.moments import find_moments
from baitline.highlights.redact import MASK, leaks, redact
from baitline.highlights.render import (
    ClipRefused,
    Line,
    call_mp4,
    chat_png,
    check_allowed,
    prepare,
    safe_audio,
)
from baitline.models import Role

RATE = 8000


@pytest.mark.parametrize(
    "text,secret",
    [
        ("Call me on 212 555 0143 now", "0143"),
        ("Call two one two, five five five, zero one four three", "zero one"),
        ("My name is Kevin Sharma", "Kevin"),
        ("Kevin here. Listen to me.", "Kevin"),
        ("I told you. Rajesh will call.", "Rajesh"),
        ("Tell him that Rajesh called", "Rajesh"),
        ("Go to www.fix-pc.example/login", "fix-pc"),
        ("Go to fix pc dot top", "dot top"),
        ("mail kevin at pay dot com", "pay dot"),
        ("Pay 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "1A1zP1"),
        ("Message me at @kevin_1", "kevin"),
        ("I live at 42 Acacia Avenue", "Acacia"),
        ("It is k e v i n one", "e v i"),
        ("Account number 12345678", "12345678"),
        ("Your code is 4471", "4471"),
        ("IBAN DE89 3704 0044 0532 0130 00", "3704"),
    ],
)
def test_details_are_masked(text, secret):
    out = redact(text)
    assert MASK in out and secret not in out, out


def test_brands_and_jokes_survive():
    t = "I am calling from Microsoft about your computer."
    assert redact(t) == t
    assert redact("Pay with a Steam gift card.") == "Pay with a Steam gift card."
    assert redact("Listen to me. Press the button.") == "Listen to me. Press the button."
    assert redact("My dahlias took second prize.") == "My dahlias took second prize."


def test_wallet_values_are_masked_too():
    w = make_wallet("q")
    for v in w.values.values():
        if len(v) > 3:
            assert not leaks(redact(f"It says {v}, dear.", wallet=w), [v]), v


def turn(i, role, text, t0=None, t1=None, tactic="", at=None):
    from baitline.models import utcnow

    meta = {} if t0 is None else {"t0": t0, "t1": t1}
    return Turn(idx=i, role=role, text=text, meta=meta, tactic=tactic, at=at or utcnow())


def test_only_clean_turns_are_audible():
    """Allow-list: untimed speech is silent, a masked turn is a beep, a clean turn is copied."""
    pcm = np.full((RATE * 10, 2), 5000, np.int16)
    lines = [
        Line(Role.SCAMMER, "hello", False, 1.0, 2.0),
        Line(Role.SCAMMER, MASK, True, 3.0, 4.0),
        Line(Role.PERSONA, "yes dear", False, 5.0, 6.0),
    ]
    caller, persona = safe_audio(pcm, RATE, lines, 1.0, 7.0)
    assert (caller[: RATE - 1] == 5000).all()
    assert (caller[RATE + 10 : 2 * RATE - 10] == 0).all()
    masked = caller[2 * RATE : 3 * RATE]
    assert not (masked == 5000).any() and masked[: RATE // 2].any()
    assert (persona[4 * RATE + 1 : 5 * RATE - 1] == 5000).all()
    assert (persona[: 4 * RATE - 1] == 0).all() and (caller[3 * RATE + 1 :] == 0).all()


def test_overlapping_speech_is_silenced():
    pcm = np.full((RATE * 6, 2), 5000, np.int16)
    lines = [Line(Role.PERSONA, "yes", False, 0.0, 4.0), Line(Role.SCAMMER, MASK, True, 1.0, 2.0)]
    _, persona = safe_audio(pcm, RATE, lines, 0.0, 5.0)
    assert (persona[RATE + 1 : 2 * RATE - 1] == 0).all()


def test_rules_for_making_clips(make_settings):
    ok = make_settings(jurisdiction="US-FEDERAL", legal_checklist_confirmed=True, store_audio=True)
    c = Conversation(
        channel="voice", provider="twilio", counterpart="+1", persona_id="margaret", memory={}
    )
    with pytest.raises(ClipRefused, match="review"):
        check_allowed(c, ok, audio=True)
    c.human_review = "real_person"
    with pytest.raises(ClipRefused):
        check_allowed(c, ok, audio=True)
    c.human_review = "scam"
    check_allowed(c, ok, audio=True)
    with pytest.raises(ClipRefused, match="legal"):
        check_allowed(c, make_settings(), audio=False)
    with pytest.raises(ClipRefused, match="audio"):
        check_allowed(c, make_settings(legal_checklist_confirmed=True), audio=True)


def test_png(tmp_path):
    lines = prepare(
        [turn(0, Role.SCAMMER, "Call 212 555 0143, this is Kevin."), turn(1, Role.PERSONA, "Is it about my beans, dear?")],
        0, 1, ["+12125550143", "Kevin"],
    )  # fmt: skip
    assert "Kevin" not in lines[0].text and lines[0].masked and not lines[1].masked
    p = chat_png(lines, tmp_path / "c.png", title="Margaret vs. a scammer")
    assert p.stat().st_size > 5000


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_mp4(tmp_path):
    t = np.arange(RATE * 6) / RATE
    tone = (np.sin(2 * np.pi * 300 * t) * 8000).astype(np.int16)
    rec = tmp_path / "r.wav"
    with wave.open(str(rec), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(np.stack([tone, tone], 1).tobytes())
    lines = [
        Line(Role.SCAMMER, "Listen to me", False, 0.2, 2.0),
        Line(Role.PERSONA, "Hold on, dear", False, 2.5, 5.0),
    ]
    p = call_mp4(rec, lines, tmp_path / "c.mp4")
    info = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "csv", str(p)],
        capture_output=True, text=True,
    ).stdout  # fmt: skip
    assert "video" in info and "audio" in info
    # the caller's 300 Hz tone must come out lower
    pcm = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(p),
            "-t",
            "1.5",
            "-ac",
            "1",
            "-ar",
            "8000",
            "-f",
            "s16le",
            "-",
        ],
        capture_output=True,
    ).stdout
    x = np.frombuffer(pcm, np.int16)[4000:11000]
    peak = np.argmax(np.abs(np.fft.rfft(x))) * 8000 / len(x)
    assert 235 < peak < 258
    with pytest.raises(ClipRefused, match="timing"):
        call_mp4(rec, [Line(Role.SCAMMER, "x", False, None, None)], tmp_path / "d.mp4")


def test_moments_prefer_frustration():
    ts = []
    for i in range(20):
        role = Role.SCAMMER if i % 2 == 0 else Role.PERSONA
        text = "How many times do I have to tell you?" if i == 10 else "Go on"
        ts.append(turn(i, role, text, tactic="tangent" if i == 11 else "ask_name"))
    best = find_moments(ts)[0]
    assert best.start <= 10 <= best.end
    assert "scammer loses patience" in best.reasons
