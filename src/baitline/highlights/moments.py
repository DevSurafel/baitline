"""Find the best moments of a conversation with simple, explainable scores."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from baitline.db import Turn
from baitline.engine.state_machine import detect_signals
from baitline.models import Role

FUNNY = {"tangent": 3.0, "mishear": 3.0, "read_wrong_thing": 2.5, "wrong_button": 2.0, "hold_on": 2.0,
         "mix_up": 1.5, "device_updating": 1.0, "fixed": 1.5}  # fmt: skip


@dataclass
class Moment:
    start: int
    end: int
    score: float
    reasons: list[str] = field(default_factory=list)


def find_moments(turns: Sequence[Turn], *, size: int = 6, top: int = 3) -> list[Moment]:
    scored: list[Moment] = []
    for i in range(len(turns)):
        window = turns[i : i + size]
        if len(window) < 3 or window[0].role != Role.SCAMMER:
            continue
        m = Moment(window[0].idx, window[-1].idx, 0.0)
        for t in window:
            if t.role == Role.PERSONA and (pts := FUNNY.get(t.tactic, 0)):
                m.score += pts
                m.reasons.append(f"persona: {t.tactic.replace('_', ' ')}")
            elif t.role == Role.SCAMMER:
                signals = detect_signals(t.text)
                if "frustration" in signals:
                    m.score += 4
                    m.reasons.append("scammer loses patience")
                if "bot_question" in signals:
                    m.score += 2
                    m.reasons.append("scammer asks if it is a bot")
        gap = (window[-1].at - window[0].at).total_seconds()
        if gap >= 60:
            m.score += min(3.0, gap / 60)
            m.reasons.append(f"long stall ({round(gap)} s)")
        if m.score:
            m.reasons = sorted(set(m.reasons))
            scored.append(m)
    scored.sort(key=lambda m: -m.score)
    chosen: list[Moment] = []
    for m in scored:
        if all(m.end < c.start or m.start > c.end for c in chosen):
            chosen.append(m)
        if len(chosen) == top:
            break
    return chosen
