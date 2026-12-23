"""Canary generator: fake details that cannot belong to anyone.

Every value is deliberately unusable:

* card numbers fail the Luhn check, so no issuer can have issued them;
* US phone numbers use 555-0100 to 555-0199, reserved for fiction (NANPA);
  UK numbers use Ofcom's drama range 07700 900000 to 900999;
* US SSNs start with area 000, which is never assigned;
* IBANs fail the mod-97 check and US routing numbers fail the ABA checksum;
* e-mail addresses use example.com (RFC 2606) or a domain the operator controls.

References are listed in docs/DECISIONS.md.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

from baitline.intel.validators import aba_ok, iban_ok, luhn_ok

STREETS = ["Marzipan Lane", "Thimble Row", "Wobbly Acre", "Teacup Rise", "Pumpernickel Way"]
TOWNS = ["Little Fumbling", "Upper Dithering", "Nether Muddle", "Great Pottering"]
FIRST = ["Arthur", "Beryl", "Clive", "Doris", "Edgar", "Flora", "Gordon", "Hattie"]
LAST = ["Bumblethorpe", "Crumpington", "Dawdleby", "Fiddlewick", "Mufflebrook", "Trundleton"]

SPOKEN = {
    "card": "the long number on the front",
    "card_expiry": "the date on the card",
    "cvv": "the three numbers on the back",
    "otp": "the code it sent me",
    "ssn": "my social",
    "dob": "my birthday",
    "address": "my address",
    "email": "my email",
    "phone": "my number",
    "bank_account": "the account number",
    "routing": "the routing number",
    "iban": "the long account code",
    "gift_card": "the number under the scratchy bit",
    "password": "my password",
}


@dataclass
class Wallet:
    """Fake details for one conversation, reproducible from its seed."""

    values: dict[str, str]
    tokens: list[str] = field(default_factory=list)

    def digit_strings(self) -> list[str]:
        return [re.sub(r"\D", "", v) for v in self.values.values() if re.search(r"\d", v)]


def _digits(rng: random.Random, n: int) -> str:
    return "".join(rng.choice("0123456789") for _ in range(n))


def _until_invalid(make, valid) -> str:  # type: ignore[no-untyped-def]
    while True:
        value = make()
        if not valid(value):
            return value


def _group(value: str, size: int = 4) -> str:
    return " ".join(value[i : i + size] for i in range(0, len(value), size))


def make_wallet(seed: str, email_domain: str = "example.com", *, uk: bool = False) -> Wallet:
    rng = random.Random(f"wallet:{seed}")
    token = "".join(rng.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))
    first, last = rng.choice(FIRST), rng.choice(LAST)
    card = _until_invalid(lambda: "4" + _digits(rng, 15), luhn_ok)
    routing = _until_invalid(lambda: _digits(rng, 9), aba_ok)
    iban = _until_invalid(lambda: "GB" + _digits(rng, 2) + "XXXX" + _digits(rng, 14), iban_ok)
    phone = f"07700 900{rng.randrange(1000):03d}" if uk else f"(202) 555-01{rng.randrange(100):02d}"
    values = {
        "full_name": f"{first} {last}",
        "card": _group(card),
        "card_expiry": f"{rng.randint(1, 12):02d}/{rng.randint(10, 19)}",  # already expired
        "cvv": _digits(rng, 3),
        "otp": _digits(rng, 6),
        "ssn": f"000-{rng.randint(10, 99)}-{rng.randint(1000, 9999)}",
        "dob": f"{rng.randint(1, 28)} {rng.choice(['March', 'June', 'October'])} 1947",
        "address": f"{rng.randint(2, 99)} {rng.choice(STREETS)}, {rng.choice(TOWNS)}",
        "email": f"{first}.{last}.{token}@{email_domain}".lower(),
        "phone": phone,
        "bank_account": "000000" + _digits(rng, 4),
        "routing": routing,
        "iban": _group(iban),
        # Letters I, O and U plus a wrong length: no retailer format uses this.
        "gift_card": f"OIU{_digits(rng, 3)}-OOPS-{_digits(rng, 3)}",
        "password": rng.choice(
            ["Password but with a capital P", "the cat's name", "it's just dots"]
        ),
    }
    return Wallet(values, [token])
