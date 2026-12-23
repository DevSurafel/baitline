"""Structured memory, so a persona never contradicts itself.

``claims`` turns a sentence into comparable facts ("I'm 74" -> age=74). The same facts come from the
persona file, so a reply that disagrees with the file or with an earlier reply is rejected.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from baitline.engine.speech import ONES, TEENS, TENS

RELATIONS = (
    "husband|wife|son|daughter|brother|sister|grandson|granddaughter|boss|neighbour|neighbor"
)
PETS = "cat|dog|parrot|budgie|rabbit|goldfish|tortoise|hamster"
NAME = r"([A-Z][a-z]{2,})"
NOT_NAMES = {
    "The", "And", "But", "She", "His", "Her", "They", "Who", "That", "This", "When", "Now", "Then",
    "Not", "Really", "Sorry", "Just", "Well", "Yes", "What", "Where", "Always", "Says", "Said", "Has", "Was", "Told", "Let",
}  # fmt: skip


def _age(words: str) -> str | None:
    w = words.lower().replace("-", " ").split()
    if len(w) == 1 and w[0].isdigit():
        return w[0]
    if w and w[0] in TENS:
        return TENS[w[0]] + (ONES.get(w[1], "0") if len(w) > 1 else "0")
    if w and w[0] in TEENS:
        return TEENS[w[0]]
    return None


def claims(text: str) -> dict[str, str]:
    """Facts the speaker states about themself."""
    out: dict[str, str] = {}
    tens = "|".join(TENS)
    ones = "|".join(ONES)
    num = rf"(\d{{2}}|(?:{tens})(?:[ -](?:{ones}))?|{'|'.join(TEENS)})"
    for m in re.finditer(
        rf"\b(?:I'm|I am|I'll be|I turned)\s+(?:only |nearly |almost )?{num}\b"
        r"(?!\s*(?:percent|%|minutes?|hours?|miles?|seconds?|pounds|dollars|quid))",
        text,
        re.I,
    ):
        if age := _age(m[1]):
            out["age"] = age
    for m in re.finditer(
        rf"\b[Mm]y (?:late |old |little |oldest |youngest )?({RELATIONS}),? {NAME}", text
    ):
        if m[2] not in NOT_NAMES:
            out[f"name:{_rel(m[1])}"] = m[2]
    for m in re.finditer(rf"\b(?:[Mm]y |[Tt]he |[Oo]ur )({PETS}),? {NAME}", text):
        if m[2] not in NOT_NAMES:
            out[f"name:{m[1].lower()}"] = m[2]
    for m in re.finditer(
        rf"\b[Mm]y ({RELATIONS}|{PETS})(?:'s name is| is called| is named) {NAME}", text
    ):
        out[f"name:{_rel(m[1])}"] = m[2]
    for m in re.finditer(rf"\b[Mm]y name(?:'s| is) {NAME}", text):
        out["self"] = m[1]
    # "I'm Kevin, from Microsoft": a persona has one name and keeps it.
    for m in re.finditer(rf"\b(?:I'm|I am) {NAME}\b(?!')", text):
        if m[1] not in NOT_NAMES:
            out["self"] = m[1]
    if re.search(r"\bI (?:live alone|live on my own)\b", text, re.I):
        out["lives_alone"] = "yes"
    if re.search(r"\bI(?:'ve| have) never been married\b", text, re.I):
        out["never_married"] = "yes"
    return out


def _rel(word: str) -> str:
    return {"neighbor": "neighbour"}.get(word.lower(), word.lower())


@dataclass
class Memory:
    facts: dict[str, str] = field(default_factory=dict)
    shared: dict[str, str] = field(default_factory=dict)  # wallet kind -> value already told
    used_lines: list[str] = field(default_factory=list)

    @classmethod
    def from_persona(cls, name: str, age: int, facts: dict[str, str]) -> Memory:
        base = {"age": str(age), "self": name.split()[0]}
        for key, value in facts.items():
            k = key.lower()
            if re.fullmatch(RELATIONS + "|" + PETS, k):
                base[f"name:{_rel(k)}"] = value.split()[0].strip(",")
            elif k in ("lives_alone", "never_married"):
                base[k] = value
        return cls(facts=base)

    def contradictions(self, text: str) -> list[str]:
        """Claims in ``text`` that disagree with what is already on record."""
        bad = []
        for key, value in claims(text).items():
            known = self.facts.get(key)
            if known is not None and known.lower() != value.lower():
                bad.append(f"{key}: said {value!r}, on record {known!r}")
        return bad

    def remember(self, text: str) -> None:
        for key, value in claims(text).items():
            self.facts.setdefault(key, value)
        self.used_lines = [*self.used_lines[-40:], text]

    def to_dict(self) -> dict:
        return {"facts": self.facts, "shared": self.shared, "used_lines": self.used_lines}
