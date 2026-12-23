"""Which channels may run undercover, and where the AI must be disclosed.

Baitline personas stay in character only where nothing we have read forbids it. Hosted providers
restrict undisclosed AI or misleading identities, so on those the persona opens with a plain AI
disclosure unless the operator records the written permission they hold.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import yaml

from baitline.config import Settings, content_dir

EU_MEMBERS = frozenset(
    "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split()
)


@dataclass(frozen=True)
class ProviderRule:
    disclose_by_default: bool
    reason: str
    url: str


PROVIDER_RULES: dict[str, ProviderRule] = {
    "twilio": ProviderRule(
        True,
        "The AUP bars creating a false identity or misleading others about a sender's identity.",
        "https://www.twilio.com/en-us/legal/aup",
    ),
    "telnyx": ProviderRule(
        True,
        "The AUP bars AI voices that mislead people into thinking they are speaking with a human.",
        "https://telnyx.com/acceptable-use-policy",
    ),
    "whatsapp": ProviderRule(
        True,
        "The Business Messaging Policy bars misleading people and requires a human contact path.",
        "https://whatsappbusiness.com/policy/",
    ),
    "telegram": ProviderRule(
        True,
        "The Bot Developer Terms bar bots that misrepresent what they do.",
        "https://telegram.org/tos/bot-developers",
    ),
    "smtp": ProviderRule(
        False, "Your own mailbox: check your mail host's terms.", "docs/PROVIDERS.md"
    ),
    "simulator": ProviderRule(False, "Local simulator, no third party involved.", ""),
}


@dataclass(frozen=True)
class Jurisdiction:
    code: str
    consent: str = "unknown"
    ai_disclosure: str = "check"
    note: str = ""


@lru_cache
def _table() -> dict[str, dict[str, str]]:
    return yaml.safe_load((content_dir("taxonomy") / "jurisdictions.yaml").read_text())


def jurisdiction_info(code: str) -> Jurisdiction:
    code = code.upper()
    row = _table().get(code)
    if row is None and code.split("-")[0] in EU_MEMBERS:
        row = _table()["EU"]
    return Jurisdiction(code, **(row or {}))


def may_stay_in_character(provider: str, settings: Settings) -> bool:
    """True only when no known rule asks for an AI disclosure on this channel."""
    if settings.always_disclose_ai:
        return False
    if provider != "simulator" and (
        jurisdiction_info(settings.jurisdiction).ai_disclosure == "required"
    ):
        return False
    rule = PROVIDER_RULES.get(provider)
    if rule is None:
        return False
    return not rule.disclose_by_default or bool(
        settings.provider_permissions.get(provider, "").strip()
    )
