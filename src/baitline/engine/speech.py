"""Turn spoken numbers and addresses into plain text ("nine one one" -> "911")."""

from __future__ import annotations

import re

ONES = {
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9",
}  # fmt: skip
TEENS = {
    "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14",
    "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18", "nineteen": "19",
}  # fmt: skip
TENS = {
    "twenty": "2", "thirty": "3", "forty": "4", "fifty": "5", "sixty": "6", "seventy": "7",
    "eighty": "8", "ninety": "9",
}  # fmt: skip
TLDS = (
    "com|net|org|info|biz|xyz|top|co|io|app|dev|me|cc|tv|live|online|site|shop|store|club|vip|win|"
    "click|link|support|help|support|finance|trade|exchange|bank|pro|uk|us|ca|au|nz|ie|de|fr|es|it|"
    "nl|eu|in|ng|za|et|ke|ru|cn|hk|sg|ph|br|mx"
)
TOKEN = re.compile(r"[A-Za-z]+|\d+|[^\sA-Za-z\d]+|\s+")


def _word_value(words: list[str], i: int) -> tuple[str, int] | None:
    """Digits for the number word at ``i`` and how many words it used."""
    w = words[i].lower()
    if w in ("double", "triple") and i + 1 < len(words) and words[i + 1].lower() in ONES:
        return ONES[words[i + 1].lower()] * (2 if w == "double" else 3), 2
    if w in ONES:
        if i + 1 < len(words) and words[i + 1].lower() == "hundred":
            return ONES[w] + "00", 2
        if i + 1 < len(words) and words[i + 1].lower() == "thousand":
            return ONES[w] + "000", 2
        return ONES[w], 1
    if w in TEENS:
        return TEENS[w], 1
    if w in TENS:
        nxt = words[i + 1].lower() if i + 1 < len(words) else ""
        if nxt in ONES and nxt not in ("zero", "oh"):
            return TENS[w] + ONES[nxt], 2
        return TENS[w] + "0", 1
    if words[i].isdigit():
        return words[i], 1
    return None


def spoken_digits(text: str) -> str:
    """Replace runs of three or more number words with digits; leave other text alone."""
    tokens = TOKEN.findall(text)
    out: list[str] = []
    i = 0
    while i < len(tokens):
        if tokens[i].isspace():
            out.append(tokens[i])
            i += 1
            continue
        j, words = i, []
        while j < len(tokens):
            if tokens[j].isspace() or tokens[j] in ("-", ",", "."):
                j += 1
                continue
            low = tokens[j].lower()
            if (
                low in ONES
                or low in TEENS
                or low in TENS
                or low in ("double", "triple", "hundred", "thousand")
            ):
                words.append(tokens[j])
            elif tokens[j].isdigit():
                words.append(tokens[j])
            else:
                break
            j += 1
        spelled = [w for w in words if not w.isdigit()]
        if len(words) >= 3 and spelled:
            digits, k = "", 0
            while k < len(words):
                got = _word_value(words, k)
                if got is None:
                    k += 1
                    continue
                digits += got[0]
                k += got[1]
            out.append(digits)
            # give back the separators we skipped after the last number word
            while j > i and (tokens[j - 1].isspace() or tokens[j - 1] in ("-", ",", ".")):
                j -= 1
            i = j
        else:
            out.append(tokens[i])
            i += 1
    return "".join(out)


def deobfuscate(text: str) -> str:
    """Undo common ways of hiding links and addresses."""
    t = re.sub(r"\bhxxp", "http", text, flags=re.I)
    t = re.sub(r"\s*[\[({]\s*(?:\.|dot)\s*[\])}]\s*", ".", t, flags=re.I)
    t = re.sub(r"\s*[\[({]\s*(?:@|at)\s*[\])}]\s*", "@", t, flags=re.I)
    # "help at secure dot com": words are only joined when they end in a known top-level domain
    host = rf"[\w-]+(?: dot [\w-]+)* dot (?:{TLDS})\b"
    t = re.sub(rf"\b([\w.-]+(?: dot [\w-]+)*) at ({host})", r"\1@\2", t, flags=re.I)
    return re.sub(
        rf"\b(?:[\w-]+(?: dot [\w-]+)*@)?{host}",
        lambda m: re.sub(r" dot ", ".", m[0], flags=re.I),
        t,
        flags=re.I,
    )
