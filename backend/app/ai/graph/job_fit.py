"""Job fit workflow: load context -> analyze job -> assess fit."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from langgraph.graph import END, START, StateGraph

from backend.app.ai.agents import FitAnalysisAgent, JobAnalysisAgent
from backend.app.ai.errors import AgentError, error_for_code
from backend.app.ai.fit_analyzer import score_fit
from backend.app.ai.graph.state import JobFitState, NodeError
from backend.app.ai.models import JobFitReport
from backend.app.ai.tools import ContextTools

logger = logging.getLogger("careerpilot.ai")

LOAD_CONTEXT = "load_candidate_context"
ANALYZE_JOB = "analyze_job"
ASSESS_FIT = "assess_fit"

NodeFn = Callable[[JobFitState], dict[str, Any]]


def _observed(name: str, fn: NodeFn) -> NodeFn:
    """Log timing/outcome and convert failures into ``errors`` state entries."""

    def run(state: JobFitState) -> dict[str, Any]:
        request_id = state.get("request_id", "-")
        started = time.perf_counter()
        try:
            update = fn(state)
        except AgentError as exc:
            logger.warning(
                "ai.node_finished node=%s request_id=%s status=failure code=%s detail=%s duration_ms=%d",
                name,
                request_id,
                exc.code,
                exc,
                (time.perf_counter() - started) * 1000,
            )
            return {"errors": [NodeError(node=name, code=exc.code, message=exc.public_message)]}
        except Exception:  # noqa: BLE001 — a node bug must not crash the request
            logger.exception("ai.node_finished node=%s request_id=%s status=error", name, request_id)
            return {"errors": [NodeError(node=name, code=AgentError.code, message=AgentError.public_message)]}
        logger.info(
            "ai.node_finished node=%s request_id=%s status=success duration_ms=%d",
            name,
            request_id,
            (time.perf_counter() - started) * 1000,
        )
        return update

    return run


def _next_unless_failed(next_node: str) -> Callable[[JobFitState], str]:
    def route(state: JobFitState) -> str:
        return END if state.get("errors") else next_node

    return route


class JobFitWorkflow:
    """Compiled LangGraph for one job fit analysis request."""

    def __init__(
        self,
        tools: ContextTools,
        job_agent: JobAnalysisAgent,
        fit_agent: FitAnalysisAgent,
    ) -> None:
        self._tools = tools
        self._job_agent = job_agent
        self._fit_agent = fit_agent
        self.graph = self._build()

    def _build(self):
        graph = StateGraph(JobFitState)
        graph.add_node(LOAD_CONTEXT, _observed(LOAD_CONTEXT, self._load_context))
        graph.add_node(ANALYZE_JOB, _observed(ANALYZE_JOB, self._analyze_job))
        graph.add_node(ASSESS_FIT, _observed(ASSESS_FIT, self._assess_fit))
        graph.add_edge(START, LOAD_CONTEXT)
        graph.add_conditional_edges(LOAD_CONTEXT, _next_unless_failed(ANALYZE_JOB), [ANALYZE_JOB, END])
        graph.add_conditional_edges(ANALYZE_JOB, _next_unless_failed(ASSESS_FIT), [ASSESS_FIT, END])
        graph.add_edge(ASSESS_FIT, END)
        return graph.compile()

    def _load_context(self, state: JobFitState) -> dict[str, Any]:
        job = self._tools.get_job(state["user_id"], state["job_id"])
        candidate = self._tools.get_candidate_profile(state["user_id"])
        return {"job": job, "candidate": candidate}

    def _analyze_job(self, state: JobFitState) -> dict[str, Any]:
        return {"job_analysis": self._job_agent.run(state["job"])}

    def _assess_fit(self, state: JobFitState) -> dict[str, Any]:
        job, candidate, analysis = state["job"], state["candidate"], state["job_analysis"]
        scoring = score_fit(candidate, job.title, job.location, analysis)
        assessment = self._fit_agent.run(candidate, job, analysis, scoring)
        return {"scoring": scoring, "assessment": assessment}

    def run(self, *, user_id: str, job_id: str, request_id: str) -> JobFitState:
        return self.graph.invoke(
            {"request_id": request_id, "user_id": user_id, "job_id": job_id, "errors": []}
        )

    def analyze(self, *, user_id: str, job_id: str, request_id: str) -> JobFitReport:
        """Run the graph; raise the first node error as its ``AgentError`` type."""
        state = self.run(user_id=user_id, job_id=job_id, request_id=request_id)
        errors = state.get("errors") or []
        if errors:
            first = errors[0]
            raise error_for_code(first.code)(f"{first.node}: {first.code}")
        scoring = state["scoring"]
        return JobFitReport(
            job_id=job_id,
            fit_score=scoring.overall_score,
            recommendation=scoring.recommendation,
            job_analysis=state["job_analysis"],
            assessment=state["assessment"],
            scoring=scoring,
        )
