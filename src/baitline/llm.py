"""Language model access: any OpenAI-compatible endpoint, Claude, or none at all."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from baitline.config import Settings


@dataclass
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    name: str
    # The provider's rules say people must be told they are talking to an AI.
    requires_disclosure: bool

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 160,
        temperature: float = 0.8,
    ) -> Completion: ...


class OpenAICompatible:
    """Chat Completions client for OpenAI, Ollama, vLLM, llama.cpp and similar servers."""

    requires_disclosure = False

    def __init__(self, s: Settings, client: httpx.AsyncClient | None = None):
        if not s.llm_model:
            raise ValueError("BAITLINE_LLM_MODEL must be set for openai_compatible")
        self.name = s.llm_model
        self._schema = s.llm_json_schema
        self._client = client or httpx.AsyncClient(timeout=s.llm_timeout_s)
        self._url = s.llm_base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {s.llm_api_key.get_secret_value()}"}

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 160,
        temperature: float = 0.8,
    ) -> Completion:
        body: dict[str, Any] = {
            "model": self.name,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if schema and self._schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "reply", "schema": schema, "strict": True},
            }
        elif schema:
            body["response_format"] = {"type": "json_object"}
        try:
            r = await self._client.post(self._url, json=body, headers=self._headers)
            r.raise_for_status()
            data = r.json()
            text = data["choices"][0]["message"]["content"] or ""
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            raise LLMError(f"{type(e).__name__}: {e}") from e
        usage = data.get("usage") or {}
        return Completion(
            text, usage.get("prompt_tokens", 0) or 0, usage.get("completion_tokens", 0) or 0
        )


class Claude:
    """Anthropic's Messages API. Its OpenAI-compatible layer is meant for trying models out, and
    current models reject the temperature we send elsewhere."""

    URL = "https://api.anthropic.com/v1/messages"
    VERSION = "2026-10-21"
    THINKING_ROOM = 2000  # current models think before they answer, and it counts as output

    requires_disclosure = True

    def __init__(self, s: Settings, client: httpx.AsyncClient | None = None):
        self.name = s.llm_model or "claude-haiku-5-5"
        self._client = client or httpx.AsyncClient(timeout=s.llm_timeout_s)
        self._headers = {
            "Authorization": f"Bearer {s.llm_api_key.get_secret_value()}",
            "anthropic-version": self.VERSION,
        }

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 160,
        temperature: float = 0.8,  # not accepted by current models, so never sent
    ) -> Completion:
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        chat = [m for m in messages if m["role"] != "system" and m["content"].strip()]
        while chat and chat[0]["role"] == "assistant":
            chat.pop(0)  # a conversation has to start with the other side
        output: dict[str, Any] = {"effort": "low"}
        if schema:
            output["format"] = {"type": "json_schema", "schema": _without_max_items(schema)}
        body: dict[str, Any] = {
            "model": self.name,
            "max_tokens": max_tokens + self.THINKING_ROOM,
            "messages": chat,
            "output_config": output,
        }
        if system:
            body["system"] = system
        try:
            r = await self._client.post(self.URL, json=body, headers=self._headers)
            if r.is_error:
                raise LLMError(f"HTTP {r.status_code}: {_error_message(r)}")
            data = r.json()
            text = "".join(b["text"] for b in data["content"] if b["type"] == "text")
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
            raise LLMError(f"{type(e).__name__}: {e}") from e
        if data.get("stop_reason") in ("refusal", "max_tokens"):
            raise LLMError(f"no usable answer: {data['stop_reason']}")
        usage = data.get("usage") or {}
        return Completion(
            text, usage.get("input_tokens", 0) or 0, usage.get("output_tokens", 0) or 0
        )


def _without_max_items(schema: Any) -> Any:
    """Claude's structured outputs do not take array length limits."""
    if isinstance(schema, dict):
        return {k: _without_max_items(v) for k, v in schema.items() if k != "maxItems"}
    return [_without_max_items(v) for v in schema] if isinstance(schema, list) else schema


def _error_message(r: httpx.Response) -> str:
    try:
        return str(r.json()["error"]["message"])[:200]
    except (KeyError, TypeError, ValueError):
        return r.reason_phrase


def make_llm(s: Settings) -> LLM | None:
    """``None`` means scripted mode: replies come from the vetted line library."""
    if s.llm_provider == "anthropic":
        return Claude(s)
    return OpenAICompatible(s) if s.llm_provider == "openai_compatible" else None


def parse_json(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        value = json.loads(m[0])
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
