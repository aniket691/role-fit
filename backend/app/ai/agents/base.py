from __future__ import annotations

from typing import Any, TypeVar

import httpx
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel

from backend.app.ai.errors import AgentError, LLMOutputError, LLMTimeoutError, LLMUnavailableError
from backend.app.ai.llm import ChatModelProvider

SchemaT = TypeVar("SchemaT", bound=BaseModel)


def _is_timeout(exc: BaseException | None) -> bool:
    while exc is not None:
        if isinstance(exc, (TimeoutError, httpx.TimeoutException)) or "timeout" in type(exc).__name__.lower():
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def invoke_structured(
    provider: ChatModelProvider,
    prompt: ChatPromptTemplate,
    schema: type[SchemaT],
    variables: dict[str, Any],
    *,
    agent: str,
) -> SchemaT:
    """Run ``prompt`` against the provider's model and return a validated ``schema``.

    Provider failures become ``LLMUnavailableError``/``LLMTimeoutError``; output
    that does not validate against ``schema`` becomes ``LLMOutputError``. Only
    exception class names are kept, so provider messages never leak.
    """
    try:
        chain = prompt | provider.chat_model().with_structured_output(schema, include_raw=True)
        result = chain.invoke(variables)
    except AgentError:
        raise
    except Exception as exc:  # noqa: BLE001 — provider SDKs raise many unrelated types
        error = LLMTimeoutError if _is_timeout(exc) else LLMUnavailableError
        raise error(f"{agent}: {type(exc).__name__}") from exc

    parsed = result.get("parsed") if isinstance(result, dict) else result
    if isinstance(parsed, schema):
        return parsed
    parsing_error = result.get("parsing_error") if isinstance(result, dict) else None
    reason = type(parsing_error).__name__ if parsing_error else "no structured output"
    raise LLMOutputError(f"{agent}: {reason}")
