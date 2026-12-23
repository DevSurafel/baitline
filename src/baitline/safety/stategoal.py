"""Filter 3: the reply must do what the state machine asked for."""

from __future__ import annotations

import re

from baitline.canary import Wallet
from baitline.engine.speech import spoken_digits
from baitline.engine.state_machine import SPECS, Decision, State

ASKS = re.compile(
    r"\?|\b(?:tell|give|spell|read|remind|show|say|repeat|explain) (?:me|it|that|the|your|out|us)\b",
    re.I,
)
ABOUT = {
    "ask_callback": r"number|call|ring|phone|reach|contact",
    "ask_payment_destination": r"pay|money|send|account|card|box|transfer|where|address|wallet|details",
    "ask_website": r"site|web|address|link|type|page|internet|bar|online",
    "ask_company": r"company|department|who|office|organi[sz]ation|business|bank|from|with|work",
    "ask_name": r"name|who|call you|spell|speaking",
    "ask_steps": r"step|next|after|then|plan|first|list|how|what|do",
    "ask_app": r"app|program|software|called|download|search|name|install",
}


def shares_wallet_value(text: str, wallet: Wallet) -> bool:
    digits = re.sub(r"\D", "", spoken_digits(text))
    low = text.lower()
    if any(len(a) >= 4 and a[:4] in digits for a in wallet.digit_strings()):
        return True
    return any(v.lower() in low for v in wallet.values.values() if len(v) > 5)


def _shingles(text: str) -> set[tuple[str, ...]]:
    w = re.findall(r"[a-z']+", text.lower())
    return {tuple(w[i : i + 4]) for i in range(len(w) - 3)}


def check_repetition(text: str, scammer_last: str, own_lines: list[str]) -> list[str]:
    """Small models like to parrot the caller or loop on their own last line."""
    mine = _shingles(text)
    if not mine:
        return []
    problems = []
    if len(mine & _shingles(scammer_last)) / len(mine) > 0.6:
        problems.append("parrots_the_caller")
    if any(len(mine & _shingles(o)) / len(mine) > 0.6 for o in own_lines[-12:]):
        problems.append("repeats_itself")
    return problems


def check_state_goal(text: str, tactic: str, decision: Decision, wallet: Wallet) -> list[str]:
    spec = SPECS[decision.state]
    problems = []
    if tactic not in decision.allowed:
        problems.append("tactic_not_allowed")
    words = len(text.split())
    if not 1 <= words <= 80 or len(text) > 500 or max(map(len, text.split()), default=0) > 60:
        problems.append("bad_length")
    if text.count("?") > spec.max_questions + 1:
        problems.append("too_many_questions")
    if decision.share_kind:
        want = wallet.values[decision.share_kind]
        digits = re.sub(r"\D", "", want)
        said = re.sub(r"\D", "", spoken_digits(text))
        if not (want.lower() in text.lower() or (len(digits) >= 3 and digits[:4] in said)):
            problems.append("detail_not_given")
    if not spec.may_share and shares_wallet_value(text, wallet):
        problems.append("shares_detail_in_wrong_state")
    if decision.state is State.EXTRACTION and tactic in ABOUT:
        if not ASKS.search(text) or not re.search(ABOUT[tactic], text, re.I):
            problems.append("misses_extraction_goal")
    if decision.state is State.EXIT and (
        "?" in text
        or not re.search(
            r"\b(bye|goodbye|cheerio|farewell|have to go|must go|take care)\b", text, re.I
        )
    ):
        problems.append("not_a_goodbye")
    return problems
