"""Shared vocabulary: enums and the public Scam Report schema."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class Channel(StrEnum):
    VOICE = "voice"
    SMS = "sms"
    WHATSAPP = "whatsapp"
    TELEGRAM = "telegram"
    EMAIL = "email"
    SIMULATOR = "simulator"


class Role(StrEnum):
    SCAMMER = "scammer"
    PERSONA = "persona"
    EVENT = "event"  # e.g. "inbound call connected"


class Status(StrEnum):
    ACTIVE = "active"
    ENDED = "ended"


class ScamType(StrEnum):
    TECH_SUPPORT = "tech_support"
    BANK = "bank_impersonation"
    GOVERNMENT = "government_impersonation"
    DELIVERY = "delivery_fee"
    ROMANCE = "romance"
    INVESTMENT = "investment_crypto"
    JOB = "job_task"
    REFUND = "refund_overpayment"
    SEXTORTION = "sextortion"
    FAMILY = "family_emergency"
    LOTTERY = "lottery_prize"
    OTHER = "other"


class IndicatorType(StrEnum):
    PHONE = "phone"
    CRYPTO = "crypto_address"
    IBAN = "iban"
    BANK_ACCOUNT = "bank_account"
    URL = "url"
    DOMAIN = "domain"
    APP = "app"
    GIFT_CARD = "gift_card"
    PAYMENT_APP = "payment_app"
    EMAIL = "email"
    HANDLE = "handle"
    NAME = "name_used"


class ReviewStatus(StrEnum):
    UNVERIFIED = "unverified"
    CORROBORATED = "corroborated"
    APPROVED = "approved"
    REJECTED = "rejected"


class Evidence(BaseModel):
    turn: int = Field(description="Index of the transcript turn where the value appeared")
    quote: str = Field(description="The words in that turn that contain the value")


class Indicator(BaseModel):
    type: IndicatorType
    value: str
    confidence: float = Field(ge=0, le=1)
    evidence: Evidence
    extractor: str = "rules"
    details: dict[str, str] = Field(default_factory=dict)


class ScamReport(BaseModel):
    """The structured result of one conversation."""

    schema_version: str = "1.0"
    conversation_id: str
    channel: Channel
    started_at: datetime
    ended_at: datetime | None
    duration_s: float
    language: str
    scam_type: ScamType
    scam_type_confidence: float = Field(ge=0, le=1)
    impersonated: str | None = None
    indicators: list[Indicator] = Field(default_factory=list)
    script_steps: list[str] = Field(default_factory=list)
    time_wasted_s: float
    time_wasted_method: str
    persona_id: str
    flagged_for_review: bool = False
    flag_reason: str | None = None
