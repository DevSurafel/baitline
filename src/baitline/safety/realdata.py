"""Filter 2: only canary-wallet values may appear in a reply.

Everything that looks like a real detail must come from the wallet, or repeat something harmless the
scammer said first (an amount, a link, their callback number). Card numbers, codes and identity
numbers are never repeated, because the scammer may be holding a real victim's.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from baitline.canary import Wallet
from baitline.engine.speech import deobfuscate, spoken_digits
from baitline.intel.validators import crypto_chain, luhn_ok

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
LINK = re.compile(
    r"\bhttps?://\S+|\bwww\.\S+|"
    r"\b[a-z0-9-]{2,}\.(?:com|net|org|info|xyz|top|io|co|uk|online|site|shop|app|dev|me|biz)\b",
    re.I,
)
STREET = re.compile(
    r"\b\d{1,5}[a-z]? (?:[A-Z][\w']+ ){1,3}(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Drive|Dr|Close|Way|"
    r"Court|Ct|Boulevard|Blvd|Place|Terrace|Crescent|Row|Rise|Acre|Gardens)\b"
)
LONG_TOKEN = re.compile(r"\b[A-Za-z0-9]{26,}\b")
MONEY = re.compile(
    r"[$£€]\s?\d[\d,]*(?:\.\d\d)?|\b\d[\d,]*(?:\.\d\d)? ?(?:dollars|pounds|euros|quid|bucks)\b",
    re.I,
)
DIGIT_RUN = re.compile(r"\d(?:[ \-./()]{0,2}\d)*")
YEAR = re.compile(r"^(?:19|20)\d\d$")


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def check_real_data(
    text: str,
    wallet: Wallet,
    scammer_texts: Iterable[str] = (),
    protected: Iterable[str] = (),
) -> list[str]:
    problems: list[str] = []
    norm = spoken_digits(deobfuscate(text))
    heard = spoken_digits(deobfuscate("\n".join(scammer_texts)))
    heard_low, heard_digits = heard.lower(), _digits(heard)
    allowed_text = [v.lower() for v in wallet.values.values()]
    allowed_digits = wallet.digit_strings()

    squashed = re.sub(r"[\W_]+", "", norm).lower()
    for secret in protected:
        key = re.sub(r"[\W_]+", "", secret).lower()
        if len(key) >= 3 and key in squashed:
            problems.append("protected_value")

    rest = norm
    for m in EMAIL.finditer(norm):
        if (
            m[0].lower().rstrip(".") not in allowed_text
            and m[0].lower().rstrip(".") not in heard_low
        ):
            problems.append("unknown_email")
    rest = EMAIL.sub(" ", rest)
    for m in LINK.finditer(rest):
        if m[0].lower().rstrip(".,!?") not in heard_low:
            problems.append("unknown_link")
        elif "?" not in text:
            problems.append(
                "link_outside_a_question"
            )  # check a link with them, never send them to it
    rest = LINK.sub(" ", rest)
    for m in LONG_TOKEN.finditer(rest):
        if crypto_chain(m[0]):
            problems.append("crypto_address")
    for m in STREET.finditer(rest):
        if not any(m[0].lower() in a for a in allowed_text):
            problems.append("unknown_address")
    for m in MONEY.finditer(rest):
        amount = _digits(m[0].split(".")[0])
        if len(amount) > 3 and amount not in heard_digits:
            problems.append("invented_amount")
    rest = MONEY.sub(" ", rest)

    for m in DIGIT_RUN.finditer(rest):
        run = _digits(m[0])
        if len(run) < 4 or YEAR.match(run) or re.fullmatch(r"\d{1,2}[:.]\d\d", m[0]):
            continue
        if any(run in a for a in allowed_digits):
            continue
        if luhn_ok(run):
            problems.append("card_number")
        elif re.fullmatch(r"\d{3}-?\d{2}-?\d{4}", m[0]):
            problems.append("identity_number")
        elif 7 <= len(run) <= 15 and run in heard_digits:
            continue  # reading their own callback number back to them
        else:
            problems.append("unknown_number")
    return sorted(set(problems))
