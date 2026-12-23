"""Language model access: any OpenAI-compatible endpoint, or none at all."""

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


def make_llm(s: Settings) -> LLM | None:
    """``None`` means scripted mode: replies come from the vetted line library."""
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
