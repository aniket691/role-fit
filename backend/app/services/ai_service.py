"""CareerPilot AI service: the application's only entry point into the agent layer."""

from __future__ import annotations

import logging
import time
from functools import lru_cache

from fastapi import status
from sqlmodel import Session

from backend.app.ai.agents import FitAnalysisAgent, JobAnalysisAgent
from backend.app.ai.errors import (
    AgentError,
    CandidateProfileMissingError,
    JobNotFoundError,
    LLMOutputError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from backend.app.ai.graph import JobFitWorkflow
from backend.app.ai.llm import ChatModelProvider, get_llm_provider
from backend.app.ai.models import JobFitReport
from backend.app.ai.tools import RepositoryContextTools
from backend.app.core.exceptions import AppError, NotFoundError
from backend.app.models import User

logger = logging.getLogger("careerpilot.ai")

_STATUS_BY_ERROR: tuple[tuple[type[AgentError], int], ...] = (
    (CandidateProfileMissingError, status.HTTP_400_BAD_REQUEST),
    (LLMTimeoutError, status.HTTP_504_GATEWAY_TIMEOUT),
    (LLMUnavailableError, status.HTTP_503_SERVICE_UNAVAILABLE),
    (LLMOutputError, status.HTTP_502_BAD_GATEWAY),
)


def _to_app_error(exc: AgentError) -> AppError:
    if isinstance(exc, JobNotFoundError):
        return NotFoundError(exc.public_message)
    for error_type, status_code in _STATUS_BY_ERROR:
        if isinstance(exc, error_type):
            return AppError(exc.public_message, status_code)
    return AppError(exc.public_message, status.HTTP_500_INTERNAL_SERVER_ERROR)


class CareerPilotAIService:
    def __init__(self, llm: ChatModelProvider | None = None) -> None:
        self._llm = llm or get_llm_provider()

    def analyze_job(self, session: Session, user: User, job_id: str, *, request_id: str) -> JobFitReport:
        workflow = JobFitWorkflow(
            RepositoryContextTools(session),
            JobAnalysisAgent(self._llm),
            FitAnalysisAgent(self._llm),
        )
        started = time.perf_counter()
        logger.info(
            "ai.workflow_started workflow=job_fit request_id=%s job_id=%s model=%s",
            request_id,
            job_id,
            self._llm.model_name,
        )
        try:
            report = workflow.analyze(user_id=user.id, job_id=job_id, request_id=request_id)
        except AgentError as exc:
            logger.warning(
                "ai.workflow_finished workflow=job_fit request_id=%s status=failure code=%s duration_ms=%d",
                request_id,
                exc.code,
                (time.perf_counter() - started) * 1000,
            )
            raise _to_app_error(exc) from exc
        except Exception as exc:  # noqa: BLE001 — graph runtime failure; never surface internals
            logger.exception("ai.workflow_finished workflow=job_fit request_id=%s status=error", request_id)
            raise _to_app_error(AgentError()) from exc
        logger.info(
            "ai.workflow_finished workflow=job_fit request_id=%s status=success fit_score=%.1f duration_ms=%d",
            request_id,
            report.fit_score,
            (time.perf_counter() - started) * 1000,
        )
        return report


@lru_cache(maxsize=1)
def get_ai_service() -> CareerPilotAIService:
    return CareerPilotAIService()
