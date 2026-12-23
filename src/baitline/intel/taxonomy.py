"""Load the taxonomy files and classify transcripts with them."""

from __future__ import annotations

import re
from functools import lru_cache

import yaml

from baitline.config import content_dir
from baitline.models import ScamType


@lru_cache
def _load(name: str) -> dict:
    return yaml.safe_load((content_dir("taxonomy") / f"{name}.yaml").read_text("utf-8"))


@lru_cache
def _type_patterns() -> dict[ScamType, list[tuple[re.Pattern[str], int]]]:
    return {
        ScamType(k): [(re.compile(p, re.I), w) for p, w in v["patterns"].items()]
        for k, v in _load("scam_types").items()
    }


@lru_cache
def step_patterns() -> dict[str, re.Pattern[str]]:
    return {k: re.compile(v, re.I | re.S) for k, v in _load("script_steps").items()}


@lru_cache
def name_patterns(kind: str) -> list[tuple[str, re.Pattern[str]]]:
    return [
        (name, re.compile(r"\b(?:" + "|".join(map(re.escape, al)) + r")\b", re.I))
        for name, al in _load("names")[kind].items()
    ]


@lru_cache
def benign_domains() -> frozenset[str]:
    return frozenset(_load("names")["benign_domains"])


def label(scam_type: str) -> str:
    entry = _load("scam_types").get(scam_type)
    return entry["label"] if entry else "Other"


def classify(texts: list[str]) -> tuple[ScamType, float]:
    """Score each type by distinct patterns matched. Confidence is the winner's share."""
    joined = "\n".join(texts)
    scores = {t: sum(w for p, w in ps if p.search(joined)) for t, ps in _type_patterns().items()}
    best = max(scores, key=lambda t: scores[t])
    total = sum(scores.values())
    if scores[best] < 3:
        return ScamType.OTHER, 0.0
    return best, round(scores[best] / total, 2)


def script_steps(texts: list[str]) -> list[str]:
    """Steps in the order the scammer used them, each listed once."""
    seen: list[str] = []
    for text in texts:
        for name, pattern in step_patterns().items():
            if name not in seen and pattern.search(text.replace("\u2019", "'")):
                seen.append(name)
    return seen
