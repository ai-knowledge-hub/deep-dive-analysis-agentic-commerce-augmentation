"""OpenRouter-backed LLM client for local/testing usage."""

from __future__ import annotations

from dataclasses import dataclass, replace, field
from typing import Any, Optional

import requests

from shared.config.env import get_settings
from shared.llm.clients.base import LLMClient
from shared.llm.openrouter_accounting import openrouter_request
from shared.llm.openrouter_budget import credential_fingerprint, read_key_budget
from shared.llm.session_scope import session_credentials
from domain.workflow.provider_errors import ProviderSessionUnavailable
from shared.llm.response_checkpoint import response_checkpoint

OPENROUTER_API_BASE = "https://openrouter.ai/api/v1/chat/completions"


@dataclass
class OpenRouterConfig:
    api_key: str | None = field(default=None, repr=False)
    model: str = "meta-llama/Meta-Llama-3-8B-Instruct"
    temperature: float = 0.3
    max_tokens: int = 1024
    site_url: str | None = None
    app_name: str | None = None

    @classmethod
    def from_settings(cls) -> "OpenRouterConfig":
        settings = get_settings()
        return cls(
            api_key=settings.openrouter_api_key,
            model=settings.openrouter_model,
            temperature=float(settings.__dict__.get("openrouter_temperature", 0.3)),
            max_tokens=int(settings.__dict__.get("openrouter_max_tokens", 1024)),
            site_url=settings.openrouter_site_url,
            app_name=settings.openrouter_app_name,
        )


class OpenRouterLLMClient(LLMClient):
    """Minimal OpenRouter client that hits the chat completions endpoint."""

    def __init__(self, config: OpenRouterConfig | None = None) -> None:
        self.config = config or OpenRouterConfig.from_settings()
        if not self.config.api_key and session_credentials() is None:
            raise ValueError(
                "OPENROUTER_API_KEY must be set when using LLM_PROVIDER=openrouter"
            )

    def _headers(self, config=None) -> dict[str, str]:
        config = config or self.config
        headers = {
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
        }
        if self.config.site_url:
            headers["HTTP-Referer"] = self.config.site_url
        if self.config.app_name:
            headers["X-Title"] = self.config.app_name
        return headers

    def _request(self, messages: list[dict[str, str]]) -> str:
        session = session_credentials()
        config = (
            replace(self.config, api_key=session["api_key"], model=session["model"])
            if session
            else self.config
        )
        payload = {
            "model": config.model,
            "messages": messages,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
        }

        def require_current_session():
            if session is not None:
                try:
                    current = session_credentials()
                except Exception:
                    raise ProviderSessionUnavailable(
                        "The reviewed OpenRouter session is unavailable before dispatch"
                    ) from None
                if current != session:
                    raise ProviderSessionUnavailable(
                        "The reviewed OpenRouter session changed before dispatch"
                    )

        def read_budget():
            # A counter recheck must not reuse credentials revoked while waiting.
            require_current_session()
            return read_key_budget(config.api_key)

        checkpoint = response_checkpoint()
        ordinal = None
        if checkpoint is not None:
            require_current_session()
            ordinal, saved = checkpoint.next(payload)
            if saved is not None:
                return saved["content"]
        with openrouter_request(
            payload,
            credential_fingerprint=credential_fingerprint(config.api_key),
            read_budget=read_budget,
            request_ordinal=ordinal,
        ) as observation:
            # Budget inspection can block on the network. Recheck a session
            # revoked during that inspection immediately before dispatch.
            require_current_session()
            try:
                response = requests.post(
                    OPENROUTER_API_BASE,
                    headers=self._headers(config),
                    json=payload,
                    timeout=60,
                )
            except requests.RequestException:
                raise requests.RequestException(
                    "OpenRouter request could not complete."
                ) from None
            if response.status_code >= 400:
                observation.response(None, outcome="provider_error")
                raise requests.HTTPError(
                    f"OpenRouter request failed (HTTP {response.status_code}).",
                )
            try:
                data = response.json(parse_float=str)
            except ValueError:
                observation.response(None, outcome="invalid_response")
                raise ValueError("OpenRouter returned an invalid response.") from None
            # Persist usage before model content is decoded or domain work can
            # fail. Model-authored text is never an accounting source.
            saved_response = None
            if checkpoint is not None:
                try:
                    choices = data.get("choices") or []
                    content = (
                        choices[0].get("message", {}).get("content") if choices else ""
                    )
                    content = "" if content is None else content
                    valid = type(content) is str and len(content.encode()) <= 131072
                except (AttributeError, TypeError, IndexError, UnicodeError):
                    valid = False
                if not valid:
                    observation.response(data, outcome="response")
                    raise ValueError(
                        "Paid response could not be checkpointed; do not repeat it"
                    )
                saved_response = {"content": content, "ordinal": ordinal}
            observation.response(
                data,
                outcome="response",
                checkpoint=saved_response,
            )
        choices = data.get("choices") or []
        if not choices:
            return ""
        content = choices[0].get("message", {}).get("content")
        return content or ""

    def generate(self, prompt: str, system_instruction: str | None = None) -> str:
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})
        return self._request(messages)

    def chat(
        self, messages: list[dict[str, str]], system_instruction: str | None = None
    ) -> str:
        openrouter_messages = []
        if system_instruction:
            openrouter_messages.append(
                {"role": "system", "content": system_instruction}
            )
        openrouter_messages.extend(messages)
        return self._request(openrouter_messages)

    def generate_with_tools(
        self,
        prompt: str,
        tools: list[dict],
        system_instruction: str | None = None,
    ) -> dict:
        tool_descriptions = "\n".join(
            f"{tool['name']}: {tool.get('description', '')}"
            for tool in tools
            if "name" in tool
        )
        full_prompt = (
            f"{tool_descriptions}\n\n{prompt}" if tool_descriptions else prompt
        )
        text = self.generate(full_prompt, system_instruction=system_instruction)
        return {"text": text}

    def raw_client(self) -> Any:
        return None


_openrouter_client: Optional[OpenRouterLLMClient] = None


def get_client() -> OpenRouterLLMClient:
    global _openrouter_client
    if _openrouter_client is None:
        _openrouter_client = OpenRouterLLMClient()
    return _openrouter_client


def reset_client() -> None:
    global _openrouter_client
    _openrouter_client = None


__all__ = ["OpenRouterLLMClient", "get_client", "reset_client", "OpenRouterConfig"]
