"""Checksum and format validators. No network, no guesses."""

from __future__ import annotations

import hashlib
import re

from Crypto.Hash import keccak

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
BECH = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def luhn_ok(number: str) -> bool:
    digits = [int(c) for c in re.sub(r"\D", "", number)]
    if not 12 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def aba_ok(number: str) -> bool:
    """US routing number: 9 digits, weights 3-7-1, first two digits in an assigned range."""
    if not re.fullmatch(r"\d{9}", number):
        return False
    d = [int(c) for c in number]
    prefix = int(number[:2])
    if not (0 <= prefix <= 12 or 21 <= prefix <= 32 or 61 <= prefix <= 72 or prefix == 80):
        return False
    return sum(w * x for w, x in zip([3, 7, 1] * 3, d, strict=True)) % 10 == 0 and number != "0" * 9


# Lengths from the SWIFT IBAN registry (common countries).
IBAN_LENGTHS = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22,
    "BR": 29, "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "DO": 28, "EE": 20,
    "EG": 29, "ES": 24, "FI": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GR": 27, "HR": 21,
    "HU": 28, "IE": 22, "IL": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20, "LB": 28,
    "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MT": 31,
    "NL": 18, "NO": 15, "PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24, "RS": 22,
    "SA": 24, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "TN": 24, "TR": 26, "UA": 29, "XK": 20,
}  # fmt: skip


def iban_ok(value: str) -> bool:
    v = re.sub(r"\s", "", value).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", v) or IBAN_LENGTHS.get(v[:2]) != len(v):
        return False
    return int("".join(str(int(c, 36)) for c in v[4:] + v[:4])) % 97 == 1


def b58decode(value: str) -> bytes | None:
    n = 0
    for c in value:
        i = B58.find(c)
        if i < 0:
            return None
        n = n * 58 + i
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return b"\0" * (len(value) - len(value.lstrip("1"))) + body


def _b58check(value: str) -> bytes | None:
    raw = b58decode(value)
    if raw is None or len(raw) != 25:
        return None
    ok = hashlib.sha256(hashlib.sha256(raw[:-4]).digest()).digest()[:4] == raw[-4:]
    return raw[:-4] if ok else None


def _bech32(value: str, hrp: str) -> bool:
    """BIP-173 / BIP-350 checksum for segwit addresses."""
    if value.lower() != value and value.upper() != value:
        return False
    v = value.lower()
    if not v.startswith(hrp + "1"):
        return False
    data = [BECH.find(c) for c in v[len(hrp) + 1 :]]
    if len(data) < 8 or min(data) < 0:
        return False
    gen = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    chk = 1
    for x in [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp] + data:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ x
        for i in range(5):
            chk ^= gen[i] if (top >> i) & 1 else 0
    return chk == (1 if data[0] == 0 else 0x2BC830A3)


def eth_checksum(address: str) -> str:
    body = address[2:].lower()
    h = keccak.new(digest_bits=256, data=body.encode()).hexdigest()
    return "0x" + "".join(c.upper() if int(h[i], 16) > 7 else c for i, c in enumerate(body))


def crypto_chain(value: str) -> tuple[str, bool] | None:
    """Return ``(chain, checksum_verified)`` or ``None`` if it is not a valid address."""
    if re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        body = value[2:]
        if body in (body.lower(), body.upper()):
            return "ETH", False  # valid format, but this spelling carries no checksum
        return ("ETH", True) if eth_checksum(value) == value else None
    if value.lower().startswith("bc1"):
        return ("BTC", True) if _bech32(value, "bc") else None
    if value.lower().startswith("ltc1"):
        return ("LITECOIN", True) if _bech32(value, "ltc") else None
    raw = _b58check(value)
    if raw:
        chain = {0x00: "BTC", 0x05: "BTC", 0x30: "LITECOIN", 0x32: "LITECOIN", 0x41: "TRON"}.get(
            raw[0]
        )
        return (chain, True) if chain else None
    if 32 <= len(value) <= 44:
        key = b58decode(value)
        if key is not None and len(key) == 32:
            return "SOL", False  # Solana addresses have no checksum
    return None
