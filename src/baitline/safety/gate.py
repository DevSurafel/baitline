"""The single gate every persona reply passes, whatever produced it."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from baitline.canary import Wallet
from baitline.engine.memory import Memory
from baitline.engine.state_machine import Decision
from baitline.safety.content import check_content
from baitline.safety.realdata import check_real_data
from baitline.safety.stategoal import check_state_goal


@dataclass
class GateResult:
    problems: dict[str, list[str]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.problems

    def flat(self) -> list[str]:
        return [f"{k}:{p}" for k, ps in self.problems.items() for p in ps]


def check_reply(
    text: str,
    *,
    tactic: str,
    decision: Decision,
    wallet: Wallet,
    memory: Memory,
    scammer_texts: Iterable[str],
    protected: Iterable[str],
    in_character: bool,
) -> GateResult:
    found = {
        "content": check_content(text, in_character=in_character),
        "real_data": check_real_data(text, wallet, scammer_texts, protected),
        "state_goal": check_state_goal(text, tactic, decision, wallet),
        "consistency": memory.contradictions(text),
    }
    return GateResult({k: v for k, v in found.items() if v})
