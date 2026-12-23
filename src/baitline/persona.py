"""Persona files: schema, loading and saving."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from baitline.engine.lines import (
    ALL_TACTICS,
    DEFAULT_LINES,
    DEFLECTIONS,
    DISCLOSURE,
    DISCLOSURE_CONFIRM,
    MIX_UP_GOODBYE,
)
from baitline.engine.state_machine import REACTIONS

REACTION_TACTICS = frozenset(REACTIONS.values())


class Voice(BaseModel):
    """Voice ids per text-to-speech provider. Synthetic catalogue voices only."""

    model_config = ConfigDict(extra="forbid")
    kokoro: str = "bf_emma"
    piper: str = "en_GB-alba-medium"
    openai: str = "sage"
    deepgram: str = "aura-2-thalia-en"
    elevenlabs: str = ""


class Pacing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reply_delay_ms: tuple[int, int] = (300, 1200)
    filler_probability: float = Field(0.6, ge=0, le=1)
    hold_seconds: tuple[int, int] = (6, 15)
    fillers: list[str] = Field(default_factory=lambda: ["Hmm.", "Oh, let me see.", "Um."])


class Fixed(BaseModel):
    """Lines that never come from a model."""

    model_config = ConfigDict(extra="forbid")
    disclosure: str = DISCLOSURE
    disclosure_confirm: str = DISCLOSURE_CONFIRM
    deflections: list[str] = Field(default_factory=lambda: list(DEFLECTIONS), min_length=1)
    mix_up_goodbye: str = MIX_UP_GOODBYE


class Persona(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,48}$")
    name: str
    age: int = Field(ge=18, le=100)
    language: str = "en"
    accent: str
    summary: str
    backstory: str
    facts: dict[str, str] = Field(min_length=3)
    quirks: list[str] = Field(min_length=2)
    stall_tactics: list[str] = Field(min_length=3, description="In-character rambles")
    knowledge_limits: list[str] = Field(min_length=1)
    voice: Voice = Field(default_factory=Voice)
    pacing: Pacing = Field(default_factory=Pacing)
    lines: dict[str, list[str]] = Field(default_factory=dict)
    fixed: Fixed = Field(default_factory=Fixed)
    review_status: str = "reviewed"

    @model_validator(mode="after")
    def _check(self) -> Persona:
        unknown = set(self.lines) - ALL_TACTICS
        if unknown:
            raise ValueError(f"unknown tactics in lines: {sorted(unknown)}")
        if self.language.split("-")[0] != "en":
            missing = (
                ALL_TACTICS
                - REACTION_TACTICS
                - {"tangent"}
                - {t for t, v in self.lines.items() if v}
            )
            if self.fixed.disclosure == DISCLOSURE or self.fixed.mix_up_goodbye == MIX_UP_GOODBYE:
                missing |= {"fixed"}
            if missing:
                raise ValueError(f"non-English personas need their own lines for {sorted(missing)}")
        return self

    @property
    def scripted_only(self) -> bool:
        """The content filters understand English, so other languages use vetted lines only."""
        return self.language.split("-")[0] != "en"

    @property
    def reactions(self) -> frozenset[str]:
        """Reactions this persona can say. Optional for other languages, so older files still load."""
        if self.language.split("-")[0] == "en":
            return REACTION_TACTICS
        return REACTION_TACTICS & {t for t, v in self.lines.items() if v}

    def lines_for(self, tactic: str) -> list[str]:
        if tactic == "tangent":
            return self.stall_tactics + self.lines.get(tactic, [])
        return self.lines.get(tactic) or DEFAULT_LINES[tactic]


def load_persona(path: Path) -> Persona:
    return Persona.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_personas(folder: Path) -> dict[str, Persona]:
    """Load every persona; files starting with ``_`` are templates and are skipped."""
    found: dict[str, Persona] = {}
    for path in sorted(folder.rglob("*.yaml")):
        if path.name.startswith("_"):
            continue
        persona = load_persona(path)
        if persona.id in found:
            raise ValueError(f"duplicate persona id {persona.id!r} in {path}")
        found[persona.id] = persona
    if not found:
        raise ValueError(f"no personas found in {folder}")
    return found


def save_persona(folder: Path, persona: Persona) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,48}", persona.id):
        raise ValueError("bad persona id")
    existing = [
        p
        for p in folder.rglob("*.yaml")
        if not p.name.startswith("_")
        and yaml.safe_load(p.read_text("utf-8")).get("id") == persona.id
    ]
    path = existing[0] if existing else folder / "custom" / f"{persona.id}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = persona.model_dump(mode="json")
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path
