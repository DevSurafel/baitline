"""Remove every indicator and personal detail from text that may be shown in public."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from functools import lru_cache

from baitline.canary import Wallet
from baitline.engine.speech import ONES, TEENS, TENS, deobfuscate, spoken_digits
from baitline.intel.extract import BARE, EMAIL, HANDLE, IBAN, NAME, TOKEN, URL, extract_rules
from baitline.intel.taxonomy import name_patterns
from baitline.models import IndicatorType

MASK = "[removed]"
NUMBER_WORD = "|".join([*ONES, *TEENS, *TENS, "hundred", "thousand", "double", "triple"])
SPOKEN_RUN = re.compile(rf"\b(?:{NUMBER_WORD})\b(?:[\s,.\-]+(?:{NUMBER_WORD}|\d+)\b){{2,}}", re.I)
DIGITS = re.compile(r"[+(]?\d(?:[\d\s().\-/]*\d)?")
SPELLED = re.compile(r"\b(?:[A-Za-z0-9][\s.\-]+){3,}[A-Za-z0-9]\b")
SPOKEN_ADDRESS = re.compile(r"\b[\w.-]+(?: at [\w-]+)? dot [\w-]+(?: dot [\w-]+)*\b", re.I)
STREET = re.compile(
    r"\b\d{0,5}\s?(?:[A-Z][\w']+ ){1,3}(?:Street|St|Road|Rd|Avenue|Ave|Lane|Drive|Close|Way|Court|"
    r"Boulevard|Place|Terrace|Crescent|Row|Rise|Acre|Gardens)\b"
)
FIRST_WORD = re.compile(r"(?:^|(?<=[.!?]\s))[A-Z][a-z]{2,}\b")
CAPITAL = re.compile(r"(?<![.!?]\s)(?<!^)(?<![\"'(])\b[A-Z][a-z]{2,}\b")
# App, gift card and payment brands say nothing about a person.
PUBLIC_NAMES = {IndicatorType.APP, IndicatorType.GIFT_CARD, IndicatorType.PAYMENT_APP}
HARMLESS = set(
    "Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May June "
    "July August September October November December Internet English Christmas Sir Madam Hello "
    "Okay Yes Google Windows Bitcoin Steam Target Walmart Razer Vanilla Zelle Venmo Play".split()
)


@lru_cache
def _everyday() -> frozenset[str]:
    """Lower-case words from our own lines, plus common ways to start a sentence."""
    from baitline.config import content_dir
    from baitline.engine.lines import DEFAULT_LINES

    text = " ".join(x for lines in DEFAULT_LINES.values() for x in lines)
    text += " ".join(p.read_text("utf-8") for p in content_dir("personas").glob("*.yaml"))
    text += (
        " listen stop press click open please madam sir because first second then also why when where who "
        "which how can will would should could did does was were are have has had give tell send buy pay go "
        "read download install type wait look see let come take put use call enter check confirm verify our "
        "their there these those they we you your my his her its this that the and but not any some all "
        "just only very good great thank thanks fine sure right wrong nobody somebody everything nothing "
        "hey after before until now never ever still again next last if so what "
    )
    return frozenset(re.findall(r"\b[a-z]{3,}\b", text))


def redact(
    text: str,
    *,
    indicators: Iterable[str] = (),
    wallet: Wallet | None = None,
    protected: Iterable[str] = (),
    mask_names: bool = True,
) -> str:
    """Mask details. When unsure, it masks too much rather than too little."""
    out = text.replace("\u2019", "'")
    values = [*indicators, *protected, *(wallet.values.values() if wallet else ())]
    for m in extract_rules([(0, "scammer", out)]):
        if m.type not in PUBLIC_NAMES:
            values.append(m.value)
    brands = [p for _, p in name_patterns("brands")]
    for value in sorted({v for v in values if len(v) >= 3}, key=len, reverse=True):
        if any(p.fullmatch(value) for p in brands):
            continue  # brand names are the public part of a scam
        out = re.sub(re.escape(value), MASK, out, flags=re.I)
    for pattern in (EMAIL, URL, IBAN, STREET):
        out = pattern.sub(MASK, out)
    out = TOKEN.sub(MASK, out)
    out = BARE.sub(MASK, out)
    out = HANDLE.sub(MASK, out)
    out = SPOKEN_ADDRESS.sub(MASK, out)
    out = SPOKEN_RUN.sub(MASK, out)
    out = SPELLED.sub(MASK, out)
    out = DIGITS.sub(lambda m: MASK if len(re.sub(r"\D", "", m[0])) >= 3 else m[0], out)
    if mask_names:
        # "Kevin here." A first word we do not know might be a name.
        out = FIRST_WORD.sub(
            lambda m: (
                m[0]
                if m[0].lower() in _everyday()
                or m[0] in HARMLESS
                or any(p.search(m[0]) for p in brands)
                else MASK
            ),
            out,
        )
        out = NAME.sub(lambda m: m[0].replace(m[1], MASK), out)
        out = CAPITAL.sub(
            lambda m: m[0] if m[0] in HARMLESS or any(p.search(m[0]) for p in brands) else MASK,
            out,
        )
    return re.sub(rf"(?:{re.escape(MASK)}[\s,.]*){{2,}}", MASK + " ", out).strip()


def leaks(text: str, values: Sequence[str]) -> list[str]:
    """Second, independent check on finished captions: any value still readable?"""
    squeeze = re.sub(r"[\W_]+", "", spoken_digits(deobfuscate(text))).lower()
    found = []
    for v in values:
        key = re.sub(r"[\W_]+", "", v).lower()
        if len(key) >= 4 and key in squeeze:
            found.append(v)
    if re.search(r"\d{5,}", re.sub(r"[\s\-().]", "", text)):
        found.append("long number")
    return found
