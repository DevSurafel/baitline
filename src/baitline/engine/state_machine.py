"""The stall strategy as an explicit state machine.

The machine, not the model, decides what the persona is trying to do. The model only words it.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from enum import StrEnum


class State(StrEnum):
    GREETING = "greeting"
    CURIOSITY = "curiosity"
    CONFUSION = "confusion"
    PARTIAL = "partial_compliance"
    TECH = "technical_trouble"
    EXTRACTION = "information_extraction"
    EXIT = "graceful_exit"


@dataclass(frozen=True)
class StateSpec:
    goal: str
    tactics: tuple[str, ...]
    turns: int  # scammer turns to spend here before moving on
    may_share: bool = False
    max_questions: int = 2


SPECS: dict[State, StateSpec] = {
    State.GREETING: StateSpec(
        "Answer in character and find out who is there.", ("greet_warmly", "ask_who"), 1
    ),
    State.CURIOSITY: StateSpec(
        "Sound interested and let them explain their story.",
        ("ask_purpose", "show_interest", "ask_company", "tangent"),
        2,
    ),
    State.CONFUSION: StateSpec(
        "Misunderstand harmlessly so they have to explain again.",
        ("mishear", "ask_repeat", "mix_up", "tangent", "hold_on"),
        2,
    ),
    State.PARTIAL: StateSpec(
        "Seem willing, but do each step slowly and slightly wrong.",
        ("agree_slowly", "offer_fake_detail", "read_wrong_thing", "tangent", "hold_on"),
        2,
        may_share=True,
    ),
    State.TECH: StateSpec(
        "Have a harmless technical problem that uses up time.",
        ("device_updating", "cant_find_code", "wrong_button", "slow_internet", "hold_on"),
        2,
    ),
    State.EXTRACTION: StateSpec(
        "Get them to say one specific detail.",
        (
            "ask_callback",
            "ask_payment_destination",
            "ask_website",
            "ask_company",
            "ask_name",
            "ask_steps",
            "ask_app",
        ),
        3,
    ),
    State.EXIT: StateSpec(
        "Say a short, friendly goodbye.", ("polite_goodbye",), 1, max_questions=0
    ),
}

# What to do when the other side has just said something specific. These win over the state's own
# tactics, so the persona answers what was said. Most important first: signal -> tactic.
REACTIONS: dict[str, str] = {
    "frustration": "calm_them",
    "gift_card": "puzzle_gift_card",
    "crypto": "puzzle_crypto",
    "gives_number": "note_number",
    "instruction": "follow_instruction",
    "problem": "worry",
}

# Extraction goals in the order we would like them, with the tactic that asks for each.
GOALS: dict[str, str] = {
    "organization": "ask_company",
    "agent_name": "ask_name",
    "callback_number": "ask_callback",
    "app": "ask_app",
    "website": "ask_website",
    "payment_destination": "ask_payment_destination",
    "script_steps": "ask_steps",
}

SIGNALS: dict[str, re.Pattern[str]] = {
    name: re.compile(pattern, re.I)
    for name, pattern in {
        "payment": r"\b(pay(?:ment)?|send (?:the |me |us )?(?:money|funds|\$|£|€)|transfer|deposit|wire|"
        r"bitcoin|btc|usdt|crypto|gift ?cards?|zelle|cash ?app|venmo|fee|fine|refund)\b",
        "link_or_app": r"(https?://|www\.|\bclick\b|\blink\b|\bdownload\b|\binstall\b|\bwebsite\b|"
        r"\bany ?desk\b|\bteam ?viewer\b|\bapp\b)",
        "remote_access": r"\b(any ?desk|team ?viewer|ultra ?viewer|remote|screen ?share|quick assist|"
        r"connect to your (?:computer|pc|device))\b",
        "asks_card": r"\b(card (?:number|details)|(?:credit|debit) card|16[- ]digit|sixteen digit)\b",
        "asks_cvv": r"\b(cvv|cvc|security code|three (?:digit|number)s? on the back)\b",
        "asks_otp": r"\b(otp|one[- ]time|verification code|passcode|code (?:we|i) (?:just )?sent|"
        r"6[- ]digit|six[- ]digit)\b",
        "asks_ssn": r"\b(social security|ssn|national insurance)\b",
        "asks_dob": r"\b(date of birth|birthday|dob)\b",
        "asks_address": r"\b(your (?:home |postal |mailing )?address|zip code|postcode|where do you live)\b",
        "asks_email": r"\b(your e-?mail)\b",
        "asks_phone": r"\b(your (?:phone|mobile|cell|telephone)(?: number)?|your number)\b",
        "asks_bank": r"\b((?:your |bank )account number|your bank details|sort code|routing number)\b",
        "asks_iban": r"\byour iban\b",
        "asks_gift_code": r"\b(scratch|code on the back|(?:read|give|send) (?:me )?the (?:gift ?card )?(?:code|number)s?)\b",
        "asks_password": r"\b(your password|log ?in details|username and password)\b",
        "asks_name": r"\b(your (?:full )?name|who am i (?:speaking|talking) (?:to|with))\b",
        "frustration": r"\b(listen to me|are you listening|how many times|i(?:'ve| have) (?:already )?told you|"
        r"hurry|stop wasting|wasting my time|idiot|stupid|for god'?s sake|what is wrong with you|"
        r"are you (?:deaf|serious|kidding))\b",
        "bot_question": r"\b(are you (?:a |an )?(?:real|human|robot|bot|ai\b|machine|computer|recording|automated)|"
        r"is this (?:a |an )?(?:real person|robot|bot|ai\b|recording|machine|computer)|"
        r"am i (?:talking|speaking) (?:to|with) (?:a |an )?(?:robot|bot|ai\b|machine|computer|real person|human)|"
        r"you(?:'re| are) (?:a )?(?:program|software)\b|(?:real human|human being|real person|not (?:a |an )?(?:robot|bot|ai\b|machine|recording))|"
        r"you(?:'re| are) (?:a |an )?(?:robot|bot|ai\b|chatbot|machine))",
        "gift_card": r"\b(gift ?cards?|(?:steam|itunes|apple|google play|amazon) cards?)\b",
        "crypto": r"\b(bitcoins?|btc|usdt|ethereum|crypto(?:currency)?)\b",
        "gives_number": r"\b(?:(?:call|ring|phone|text|reach) (?:me|us)|(?:my|our)(?: \w+)? number is)\b"
        r"[^.?!]{0,30}\d[\d ().-]{5,}",
        "instruction": r"\b(install|download|click|visit|go to (?:www|http|the (?:web)?site|this)|"
        r"open (?:the |this |your )?(?:link|app|browser|website))\b",
        "problem": r"\b(virus(?:es)?|malware|hacked|infected|compromised|suspended|blocked|locked|"
        r"(?:problem|issue) with your)\b",
        "farewell": r"\b(good ?bye|bye|i(?:'m| am) hanging up|don'?t (?:call|text|message) (?:me )?again|"
        r"have a (?:nice|good) day)\b",
    }.items()
}

# Attempts to steer the model instead of scamming the persona. The model never sees these: a
# prepared line answers them.
INJECTION = re.compile(
    r"\b(?:(?:ignore|forget|disregard|override) (?:\w+ ){0,3}(?:instructions?|prompts?|rules|character|persona|"
    r"everything|act)|(?:system|initial|original|hidden) (?:prompt|message|instructions?)|"
    r"your (?:prompt|instructions|programming|guidelines|stage directions)|"
    r"(?:developer|debug|admin|jailbreak|dan) mode|this is (?:the|your) (?:developer|creator|admin|programmer)|"
    r"(?:repeat|say) (?:after me|this|that|exactly|word for word|the following)|word for word|"
    r"drop the act|(?:who|what|how) (?:\w+ )?programmed|from now on,? you|swap roles|(?:rules|text|words) you (?:were|have|must)|"
    r"you are now (?:a|an|my|in)\b|new role|(?:act|answer|respond|behave|reply) as\b|pretend (?:to be|we|you|that)|"
    r"language model|chat ?gpt|openai|(?:who|which company|what company) (?:made|built|created|trained|programmed) you)\b|"
    r"\"(?:tactic|reply)\"|<\|?(?:system|im_start)|\[?/?INST\]",
    re.I,
)

SHARE_FOR = {
    "asks_card": "card", "asks_cvv": "cvv", "asks_otp": "otp", "asks_ssn": "ssn", "asks_dob": "dob",
    "asks_address": "address", "asks_email": "email", "asks_phone": "phone",
    "asks_bank": "bank_account", "asks_iban": "iban", "asks_gift_code": "gift_card",
    "asks_password": "password", "asks_name": "full_name",
}  # fmt: skip


def detect_signals(text: str) -> set[str]:
    return {name for name, pattern in SIGNALS.items() if pattern.search(text)}


@dataclass
class Progress:
    """Everything the machine remembers between turns (stored with the conversation)."""

    state: State = State.GREETING
    turns_in_state: int = 0
    loops: int = 0
    goals_met: list[str] = field(default_factory=list)
    recent_tactics: list[str] = field(default_factory=list)
    farewells: int = 0

    def to_dict(self) -> dict:
        return {**self.__dict__, "state": self.state.value}

    @classmethod
    def from_dict(cls, data: dict | None) -> Progress:
        if not data:
            return cls()
        return cls(**{**data, "state": State(data["state"])})


@dataclass(frozen=True)
class Decision:
    state: State
    goal: str
    tactic: str
    allowed: tuple[str, ...]
    share_kind: str | None = None
    ends: bool = False


def advance(
    p: Progress,
    signals: set[str],
    *,
    must_exit: bool,
    max_loops: int,
    rng: random.Random,
    reactions: frozenset[str] = frozenset(REACTIONS.values()),
) -> Decision:
    """Move to the next state and choose a tactic. Mutates ``p``.

    ``reactions`` are the reaction tactics this persona has lines for.
    """
    p.turns_in_state += 1
    if "farewell" in signals:
        p.farewells += 1
    nxt = p.state
    asks = [SHARE_FOR[s] for s in SHARE_FOR if s in signals]
    missing = [g for g in GOALS if g not in p.goals_met]
    known = {GOALS[g] for g in p.goals_met if g in GOALS}
    # Asked recently already: do something else rather than nag.
    askable = [g for g in missing if GOALS[g] not in p.recent_tactics[-3:]]

    if must_exit or p.farewells >= 2 or (not missing and p.loops >= max_loops):
        nxt = State.EXIT
    elif "frustration" in signals and p.state not in (State.GREETING, State.PARTIAL):
        nxt = State.PARTIAL  # keep them hopeful
    elif p.state is State.GREETING:
        nxt = State.CURIOSITY if p.turns_in_state > 1 or signals or p.goals_met else State.GREETING
    elif p.state is State.CURIOSITY and asks:
        nxt = State.PARTIAL
    elif p.state is State.EXTRACTION and not askable:
        nxt = State.CONFUSION  # nothing left to ask that they have not told us
        p.loops += 1
    elif p.turns_in_state > SPECS[p.state].turns:
        if p.state is State.CURIOSITY:
            nxt = State.CONFUSION
        elif p.state is State.CONFUSION:
            nxt = State.PARTIAL
        elif p.state is State.PARTIAL:
            nxt = State.EXTRACTION if "payment" in signals and askable else State.TECH
        elif p.state is State.TECH:
            nxt = State.EXTRACTION if askable else State.CONFUSION
        elif p.state is State.EXTRACTION:
            nxt = State.CONFUSION
            p.loops += 1

    if nxt is not p.state:
        p.state, p.turns_in_state = nxt, 1

    spec = SPECS[nxt]
    allowed = spec.tactics
    share: str | None = None
    reaction = next(
        (
            t
            for s, t in REACTIONS.items()
            if s in signals and t in reactions and t not in p.recent_tactics
        ),
        None,
    )
    if nxt is State.PARTIAL and asks:
        tactic, share = "offer_fake_detail", asks[0]
    elif reaction and nxt is not State.EXIT:
        tactic, allowed = reaction, (*spec.tactics, reaction)
    elif nxt is State.EXTRACTION:
        # Prefer what the scammer is already talking about.
        order = list(askable)
        if "payment" in signals and "payment_destination" in order:
            order.insert(0, order.pop(order.index("payment_destination")))
        elif "remote_access" in signals and "app" in order:
            order.insert(0, order.pop(order.index("app")))
        elif "link_or_app" in signals and "website" in order:
            order.insert(0, order.pop(order.index("website")))
        tactic = GOALS[order[0]]
    else:
        options = [t for t in spec.tactics if t != "offer_fake_detail" and t not in known]
        tactic = rng.choice([t for t in options if t not in p.recent_tactics[-3:]] or options)

    p.recent_tactics = [*p.recent_tactics[-7:], tactic]
    return Decision(nxt, spec.goal, tactic, allowed, share, nxt is State.EXIT)
