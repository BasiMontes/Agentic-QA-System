"""Model access behind a small protocol.

One protocol, one OpenAI-compatible adapter. OpenAI, DeepSeek, OpenRouter,
Groq and Ollama all speak this shape, so swapping providers is a base URL and
a model name, not a code change.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

import httpx

from .models import ModelCall

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4.1-mini"
DEFAULT_TIMEOUT = 90.0


class ModelError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelResponse:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class ModelClient(Protocol):
    provider: str
    model: str

    def complete_json(self, system: str, user: str) -> ModelResponse: ...


def account_call(
    client: ModelClient,
    response: ModelResponse,
    *,
    latency_ms: int,
    input_price_per_1m: float,
    output_price_per_1m: float,
) -> ModelCall:
    """Turn a model response and its latency into the audited call record."""
    cost = (
        response.prompt_tokens * input_price_per_1m
        + response.completion_tokens * output_price_per_1m
    ) / 1_000_000
    return ModelCall(
        provider=client.provider,
        model=client.model,
        prompt_tokens=response.prompt_tokens,
        completion_tokens=response.completion_tokens,
        cost_usd=cost,
        latency_ms=latency_ms,
    )


class OpenAICompatibleClient:
    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
        provider: str = "openai-compatible",
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        if not api_key:
            raise ModelError(
                "no API key: set QA_MODEL_API_KEY (copy .env.example to .env)"
            )
        self.provider = provider
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> OpenAICompatibleClient:
        raw_timeout = os.environ.get("QA_MODEL_TIMEOUT")
        timeout = DEFAULT_TIMEOUT
        if raw_timeout:
            try:
                timeout = float(raw_timeout)
            except ValueError as exc:
                raise ModelError(
                    f"QA_MODEL_TIMEOUT must be a number of seconds: {raw_timeout!r}"
                ) from exc
            if timeout <= 0:
                raise ModelError("QA_MODEL_TIMEOUT must be greater than zero")
        return cls(
            api_key=os.environ.get("QA_MODEL_API_KEY", ""),
            model=os.environ.get("QA_MODEL_NAME", DEFAULT_MODEL),
            base_url=os.environ.get("QA_MODEL_BASE_URL", DEFAULT_BASE_URL),
            timeout=timeout,
        )

    def complete_json(self, system: str, user: str) -> ModelResponse:
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ModelError(
                f"model call failed (timeout {self.timeout:g}s): {exc}"
            ) from exc

        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelError(f"unexpected model response: {exc}") from exc

        usage = data.get("usage") or {}
        return ModelResponse(
            text=text or "",
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )
