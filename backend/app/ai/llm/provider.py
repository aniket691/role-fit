"""Chat model provider boundary.

Agents depend on ``ChatModelProvider`` and receive a LangChain chat model; they
never import a vendor SDK. Supporting another backend (OpenRouter, a local
OpenAI-compatible server, ...) means registering one factory in ``_FACTORIES``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

from langchain_core.language_models import BaseChatModel

from backend.app.ai.errors import LLMUnavailableError
from backend.app.core.config import Settings, get_settings
from backend.app.integrations.llm import get_settings as get_groq_settings


class ChatModelProvider(Protocol):
    @property
    def model_name(self) -> str:
        ...

    def chat_model(self) -> BaseChatModel:
        ...


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model: str
    api_key: str = field(default="", repr=False)
    temperature: float = 0.1
    timeout_seconds: float = 45
    max_retries: int = 1

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> LLMConfig:
        cfg = settings or get_settings()
        api_key = ""
        if cfg.llm_provider == "groq":
            api_key = cfg.groq_api_key or get_groq_settings().groq_api_key
        return cls(
            provider=cfg.llm_provider,
            model=cfg.llm_model,
            api_key=api_key,
            temperature=cfg.llm_temperature,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )


def _groq(config: LLMConfig) -> BaseChatModel:
    if not config.api_key:
        raise LLMUnavailableError("GROQ_API_KEY is not configured")
    from langchain_groq import ChatGroq

    return ChatGroq(
        model=config.model,
        api_key=config.api_key,
        temperature=config.temperature,
        timeout=config.timeout_seconds,
        max_retries=config.max_retries,
    )


_FACTORIES: dict[str, Callable[[LLMConfig], BaseChatModel]] = {"groq": _groq}


class ConfiguredLLMProvider:
    """Builds (once) the chat model selected by ``LLM_PROVIDER`` / ``LLM_MODEL``."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._model: BaseChatModel | None = None
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return f"{self.config.provider}/{self.config.model}"

    def chat_model(self) -> BaseChatModel:
        with self._lock:
            if self._model is None:
                factory = _FACTORIES.get(self.config.provider)
                if factory is None:
                    raise LLMUnavailableError(f"unsupported LLM_PROVIDER '{self.config.provider}'")
                self._model = factory(self.config)
            return self._model


@lru_cache(maxsize=1)
def get_llm_provider() -> ConfiguredLLMProvider:
    return ConfiguredLLMProvider(LLMConfig.from_settings())
