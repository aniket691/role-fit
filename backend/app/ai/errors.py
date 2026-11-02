"""Errors raised inside the AI layer.

``str(exc)`` is internal detail for logs; ``public_message`` is the only text
that may reach an API client.
"""

from __future__ import annotations


class AgentError(Exception):
    code = "workflow_failed"
    public_message = "AI analysis failed. Try again later."

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail or self.public_message)


class JobNotFoundError(AgentError):
    code = "job_not_found"
    public_message = "Job not found"


class CandidateProfileMissingError(AgentError):
    code = "profile_missing"
    public_message = "Save your profile (resume, skills or target titles) before running job analysis."


class LLMUnavailableError(AgentError):
    code = "llm_unavailable"
    public_message = "The AI service is temporarily unavailable. Try again shortly."


class LLMTimeoutError(LLMUnavailableError):
    code = "llm_timeout"
    public_message = "The AI service took too long to respond. Try again."


class LLMOutputError(AgentError):
    code = "llm_invalid_output"
    public_message = "The AI returned an unusable response. Try again."


_BY_CODE: dict[str, type[AgentError]] = {
    cls.code: cls
    for cls in (
        AgentError,
        JobNotFoundError,
        CandidateProfileMissingError,
        LLMUnavailableError,
        LLMTimeoutError,
        LLMOutputError,
    )
}


def error_for_code(code: str) -> type[AgentError]:
    return _BY_CODE.get(code, AgentError)
