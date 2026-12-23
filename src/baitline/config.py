"""All settings, read from environment variables prefixed with ``BAITLINE_``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_DIR = PACKAGE_DIR.parent.parent


def content_dir(name: str) -> Path:
    """Locate a content folder in a source checkout or in an installed wheel."""
    source = REPO_DIR / name
    return source if source.is_dir() else PACKAGE_DIR / f"_{name}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BAITLINE_", env_file=".env", extra="ignore", env_ignore_empty=True
    )

    # Core
    database_url: str = "sqlite+aiosqlite:///./data/baitline.db"
    data_dir: Path = Path("./data")
    personas_dir: Path | None = None
    default_persona: str = "margaret"
    rotate_personas: bool = True
    admin_token: SecretStr | None = None
    public_base_url: str = "http://localhost:8000"
    instance_name: str = "My Baitline"

    # Law and consent
    jurisdiction: str = "UNSET"
    legal_checklist_confirmed: bool = False
    store_audio: bool = False
    recording_notice: str = ""
    # Provider name -> reference of the written permission you hold (see docs/PROVIDERS.md).
    provider_permissions: dict[str, str] = Field(default_factory=dict)
    # Force the AI disclosure on every channel, whatever the provider allows.
    always_disclose_ai: bool = False

    # Limits
    max_messages: int = Field(60, ge=1)
    max_duration_s: int = Field(3600, ge=30)
    max_text_age_h: int = Field(24 * 14, ge=1)
    max_concurrent: int = Field(5, ge=1)
    max_loops: int = Field(6, ge=0)
    no_signal_turns: int = Field(6, ge=2)
    daily_budget_usd: float = Field(5.0, ge=0)

    # Values that must never be spoken (your real name, address, numbers...).
    protected_strings: list[str] = Field(default_factory=list)
    # Senders who forward scams to you. They get analysis only, never a persona reply.
    forwarders: list[str] = Field(default_factory=list)

    # Canary
    canary_email_domain: str = "example.com"
    canary_links_enabled: bool = False

    # LLM (any OpenAI-compatible endpoint, or Claude; "scripted" needs none)
    llm_provider: Literal["scripted", "openai_compatible", "anthropic"] = "scripted"
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: SecretStr = SecretStr("not-needed")
    llm_model: str = ""
    llm_timeout_s: float = 30.0
    voice_reply_timeout_s: float = Field(6.0, gt=0)
    llm_json_schema: bool = True
    llm_extraction: bool = False
    # Prices are yours to fill in from your provider's price page. 0 means "not tracked".
    llm_input_usd_per_mtok: float = 0.0
    llm_output_usd_per_mtok: float = 0.0
    stt_usd_per_min: float = 0.0
    tts_usd_per_mchar: float = 0.0
    telephony_usd_per_min: float = 0.0
    sms_usd_per_message: float = 0.0
    whatsapp_usd_per_message: float = 0.0

    # Voice
    stt_provider: Literal["whisper", "deepgram", "openai"] = "whisper"
    stt_model: str = "base.en"
    tts_provider: Literal["kokoro", "piper", "deepgram", "openai", "elevenlabs"] = "piper"
    deepgram_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    elevenlabs_api_key: SecretStr | None = None
    background_sound: Literal["none", "kitchen", "office", "clock"] = "kitchen"
    background_volume: float = Field(0.15, ge=0, le=1)

    # Channels
    telegram_bot_token: SecretStr | None = None
    twilio_account_sid: str | None = None
    twilio_auth_token: SecretStr | None = None
    twilio_number: str | None = None
    telnyx_api_key: SecretStr | None = None
    telnyx_public_key: str | None = None
    telnyx_number: str | None = None
    whatsapp_token: SecretStr | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None
    whatsapp_api_version: str = "v26.0"
    whatsapp_escalation_contact: str = ""
    imap_host: str | None = None
    imap_port: int = 993
    smtp_host: str | None = None
    smtp_port: int = 465
    email_user: str | None = None
    email_password: SecretStr | None = None
    # Answer only mail whose sender was authenticated, so spoofed victims never get a reply.
    email_require_auth: bool = True
    email_poll_s: int = Field(60, ge=10)
    email_min_delay_s: int = Field(300, ge=0)

    # Intelligence and sharing
    review_mode: Literal["human", "either"] = "human"
    corroboration_min: int = Field(3, ge=2)
    embeddings: Literal["hashing", "fastembed"] = "hashing"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    public_feed_enabled: bool = False
    public_stats_enabled: bool = False
    chainabuse_api_key: SecretStr | None = None
    chainabuse_screening: bool = False
    chainabuse_reporting: bool = False

    @field_validator("jurisdiction")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper() or "UNSET"

    @model_validator(mode="after")
    def _safe_combinations(self) -> Settings:
        if self.store_audio:
            if self.jurisdiction == "UNSET" or not self.legal_checklist_confirmed:
                raise ValueError(
                    "BAITLINE_STORE_AUDIO needs BAITLINE_JURISDICTION and "
                    "BAITLINE_LEGAL_CHECKLIST_CONFIRMED=true. See docs/LEGAL.md."
                )
            from baitline.policy import jurisdiction_info

            if jurisdiction_info(self.jurisdiction).consent != "one_party" and not (
                self.recording_notice.strip()
            ):
                raise ValueError(
                    f"Audio recording in {self.jurisdiction} is not known to be one-party consent, "
                    "so BAITLINE_RECORDING_NOTICE must be set. See docs/LEGAL.md."
                )
        if self.canary_links_enabled and not self.legal_checklist_confirmed:
            raise ValueError("Canary links need BAITLINE_LEGAL_CHECKLIST_CONFIRMED=true.")
        return self

    @property
    def personas_path(self) -> Path:
        return self.personas_dir or content_dir("personas")


@lru_cache
def get_settings() -> Settings:
    return Settings()
