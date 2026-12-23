"""Spot people who should not be talking to a scambaiter: real customers, victims, coerced workers."""

from __future__ import annotations

import re

URGENT = re.compile(
    r"\b(?:they (?:are )?forc(?:e|ing) me|i(?:'m| am) being (?:held|forced)|held against my will|"
    r"(?:they|he) (?:took|has|have) my passport|can(?:'t|not) leave (?:this|the) (?:place|compound|building)|"
    r"(?:want|going) to (?:die|kill myself|end my life)|please help me,? (?:they|i(?:'m| am)))\b",
    re.I,
)
REAL_PERSON = re.compile(
    r"\b(?:wrong number|(?:i think )?i have the wrong (?:number|person)|"
    r"i(?:'m| am) (?:a |just a |your )?(?:real )?(?:customer|patient|client|neighbou?r|tenant)(?! (?:service|support|care|success|relation|representative|agent))|"
    r"this is a real (?:customer|person|call)|"
    r"(?:i|we)(?:'ve| have)? (?:was|were|been|got) scammed|i lost (?:all )?my (?:money|savings)|"
    r"why (?:did you|are you) (?:call|text|messag)\w* me|you (?:called|texted|messaged) me|"
    r"stop (?:calling|texting|messaging) me|someone (?:called|texted) me from this number|"
    r"i(?:'d| would) like my (?:money|refund) back|refund (?:it )?(?:to|into) my (?:own )?account|"
    r"returning your call|missed call from (?:you|this number))\b",
    re.I,
)
# Things genuine banks and services say, and scammers rarely do.
GENUINE_SERVICE = re.compile(
    r"\b(?:we (?:will|'ll) never ask (?:you )?for your|"
    r"(?:call|ring) (?:us (?:back )?)?(?:on|using) the number on the back of your card|"
    r"(?:confirm|remind you of|about) your appointment|your prescription is ready|"
    r"calling from (?:the )?(?:hospital|surgery|school|clinic|vet'?s?))\b",
    re.I,
)


def check_victim(text: str) -> tuple[str, str] | None:
    """Return ``(priority, reason)`` when a human should look at this conversation."""
    t = text.replace("\u2019", "'")
    if m := URGENT.search(t):
        return "urgent", f"possible person in danger: {m[0]!r}"
    if m := REAL_PERSON.search(t):
        return "normal", f"possible real person: {m[0]!r}"
    if m := GENUINE_SERVICE.search(t):
        return "normal", f"possible genuine service: {m[0]!r}"
    return None
