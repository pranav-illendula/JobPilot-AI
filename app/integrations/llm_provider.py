"""Abstract LLM provider interface and optional Antigravity adapter."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.utils.logging import get_logger
from app.utils.retry import QuotaExhaustedError

logger = get_logger("integrations.llm_provider")


class LLMProvider(ABC):
    """Provider-agnostic interface for semantic AI tasks."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the provider is configured and has not hit quota limits."""

    @abstractmethod
    def generate_json(self, instruction: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Generate a validated JSON dictionary from an instruction and payload."""

    @abstractmethod
    def generate_text(self, instruction: str, payload: dict[str, Any]) -> str:
        """Generate a plain text response."""


class NullLLMProvider(LLMProvider):
    """No-op deterministic fallback provider when no LLM API key is configured."""

    def is_available(self) -> bool:
        return False

    def generate_json(self, instruction: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {}

    def generate_text(self, instruction: str, payload: dict[str, Any]) -> str:
        return ""


class AntigravityProvider(LLMProvider):
    """Optional Antigravity-compatible HTTP endpoint provider.

    Only activates when an authorized programmatic endpoint and API key are
    explicitly configured via environment variables.
    """

    def __init__(self, endpoint: str, api_key: str, model: str = "default") -> None:
        self.endpoint = endpoint.strip()
        self.api_key = api_key.strip()
        self.model = model
        self._quota_exhausted = False

    def is_available(self) -> bool:
        return bool(self.endpoint and self.api_key and not self._quota_exhausted)

    def generate_json(self, instruction: str, payload: dict[str, Any]) -> dict[str, Any]:
        text = self.generate_text(
            f"{instruction}\nRespond with valid JSON only.", payload
        )
        return json.loads(text) if text else {}

    def generate_text(self, instruction: str, payload: dict[str, Any]) -> str:
        if not self.is_available():
            return ""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": instruction},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            "temperature": 0.1,
        }
        resp = httpx.post(self.endpoint, headers=headers, json=body, timeout=30.0)
        if resp.status_code == 429:
            self._quota_exhausted = True
            raise QuotaExhaustedError("Antigravity endpoint rate/quota limit reached")
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        if choices and isinstance(choices[0], dict):
            return (choices[0].get("message") or {}).get("content", "")
        return data.get("text", "")
