"""LangGraph job fit workflow. The LLM is always a scripted fake; no network calls."""

from __future__ import annotations

import logging
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field, PrivateAttr, ValidationError
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend.app.ai.agents import FitAnalysisAgent, JobAnalysisAgent
from backend.app.ai.agents.fit_analysis import MAX_RESUME_CHARS
from backend.app.ai.errors import (
    CandidateProfileMissingError,
    JobNotFoundError,
    LLMOutputError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from backend.app.ai.fit_analyzer import score_fit
from backend.app.ai.graph import ANALYZE_JOB, ASSESS_FIT, LOAD_CONTEXT, JobFitWorkflow
from backend.app.ai.llm import ConfiguredLLMProvider, LLMConfig
from backend.app.ai.models import (
    CandidateProfile,
    FitAssessment,
    JobAnalysis,
    JobContext,
    JobFitReport,
)
from backend.app.ai.tools import RepositoryContextTools
from backend.app.core.dependencies import get_current_user
from backend.app.db.session import get_session
from backend.app.main import app
from backend.app.models import Job, Profile, SearchRun, User
from backend.app.services.ai_service import CareerPilotAIService, get_ai_service

NO_TOOL_CALL = object()
RESUME_MARKER = "SENSITIVE-RESUME-MARKER"

JOB = JobContext(
    id="job-1",
    title="Senior Data Engineer",
    company="Acme",
    location="Remote - India",
    description="We need Python, SQL and Airflow. 5+ years. AWS preferred.",
    source="remotive",
)
CANDIDATE = CandidateProfile(
    name="Ada",
    resume_text=f"Built Python and SQL pipelines on Airflow for 6 years. {RESUME_MARKER}",
    target_titles=["Data Engineer"],
    skills=["Python", "SQL", "Airflow"],
    years_experience=6,
    locations=["India"],
    work_mode="remote",
    country="in",
)
JOB_ANALYSIS_ARGS: dict[str, Any] = {
    "title": "Senior Data Engineer",
    "location": "Remote - India",
    "work_mode": "remote",
    "required_skills": ["Python", "SQL", "Airflow"],
    "preferred_skills": ["AWS"],
    "years_experience_required": 5,
    "minimum_experience_months": 60,
    "education_requirements": [],
    "responsibilities": ["Build data pipelines"],
    "summary": "Senior data engineering role. Owns batch pipelines.",
    "seniority": "senior",
    "experience_requirements": ["5+ years in data engineering"],
    "qualifications": [],
}
FIT_ARGS: dict[str, Any] = {
    "summary": "Strong fit for the role.",
    "strengths": ["6 years with Python, SQL and Airflow"],
    "skill_gaps": ["No AWS evidence"],
    "experience_match": "6 years exceeds the 5 years requested.",
    "explanation": "All required skills match; only the preferred AWS experience is missing.",
}


class FakeToolCallingModel(BaseChatModel):
    """Answers each call with the next scripted response, delivered as a tool call
    so LangChain's real structured-output parser validates it."""

    responses: list[Any]
    prompts: list[str] = Field(default_factory=list)
    _tool_name: str = PrivateAttr(default="")

    @property
    def _llm_type(self) -> str:
        return "fake-tool-calling"

    def bind_tools(self, tools: Any, *, tool_choice: Any = None, **kwargs: Any) -> FakeToolCallingModel:
        self._tool_name = convert_to_openai_tool(tools[0])["function"]["name"]
        return self

    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        self.prompts.append("\n".join(str(message.content) for message in messages))
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        if response is NO_TOOL_CALL:
            message = AIMessage(content="Looks like a good job to me.")
        else:
            message = AIMessage(
                content="",
                tool_calls=[{"name": self._tool_name, "args": response, "id": f"call_{len(self.prompts)}"}],
            )
        return ChatResult(generations=[ChatGeneration(message=message)])


class FakeProvider:
    model_name = "fake/model"

    def __init__(self, model: BaseChatModel) -> None:
        self.model = model

    def chat_model(self) -> BaseChatModel:
        return self.model


class FakeTools:
    def __init__(self, *, job_error: Exception | None = None, profile_error: Exception | None = None) -> None:
        self.job_error = job_error
        self.profile_error = profile_error

    def get_job(self, user_id: str, job_id: str) -> JobContext:
        if self.job_error:
            raise self.job_error
        return JOB

    def get_candidate_profile(self, user_id: str) -> CandidateProfile:
        if self.profile_error:
            raise self.profile_error
        return CANDIDATE


def fake_model(*responses: Any) -> FakeToolCallingModel:
    return FakeToolCallingModel(responses=list(responses))


def workflow(model: FakeToolCallingModel, tools: Any | None = None) -> JobFitWorkflow:
    provider = FakeProvider(model)
    return JobFitWorkflow(tools or FakeTools(), JobAnalysisAgent(provider), FitAnalysisAgent(provider))


def run(flow: JobFitWorkflow) -> dict[str, Any]:
    return dict(flow.run(user_id="u-1", job_id="job-1", request_id="req-1"))


# 1. Graph initialization ------------------------------------------------------------


def test_graph_initialization() -> None:
    graph = workflow(fake_model()).graph.get_graph()
    assert {LOAD_CONTEXT, ANALYZE_JOB, ASSESS_FIT, "__start__", "__end__"} <= set(graph.nodes)
    edges = {(edge.source, edge.target) for edge in graph.edges}
    assert ("__start__", LOAD_CONTEXT) in edges
    assert (LOAD_CONTEXT, ANALYZE_JOB) in edges
    assert (ANALYZE_JOB, ASSESS_FIT) in edges
    assert (ASSESS_FIT, "__end__") in edges


# 2. State transitions ---------------------------------------------------------------


def test_state_transitions_in_order() -> None:
    flow = workflow(fake_model(JOB_ANALYSIS_ARGS, FIT_ARGS))
    updates = list(
        flow.graph.stream(
            {"request_id": "r", "user_id": "u-1", "job_id": "job-1", "errors": []},
            stream_mode="updates",
        )
    )
    assert [next(iter(update)) for update in updates] == [LOAD_CONTEXT, ANALYZE_JOB, ASSESS_FIT]
    assert set(updates[0][LOAD_CONTEXT]) == {"job", "candidate"}
    assert set(updates[1][ANALYZE_JOB]) == {"job_analysis"}
    assert set(updates[2][ASSESS_FIT]) == {"scoring", "assessment"}


def test_full_workflow_produces_report() -> None:
    model = fake_model(JOB_ANALYSIS_ARGS, FIT_ARGS)
    flow = workflow(model)
    report = flow.analyze(user_id="u-1", job_id="job-1", request_id="req-1")

    expected = score_fit(CANDIDATE, JOB.title, JOB.location, JobAnalysis.model_validate(JOB_ANALYSIS_ARGS))
    assert isinstance(report, JobFitReport)
    assert report.fit_score == expected.overall_score
    assert report.recommendation == expected.recommendation == "APPLY"
    assert report.scoring.matched_skills == ["Python", "SQL", "Airflow"]
    assert report.job_analysis.required_skills == ["Python", "SQL", "Airflow"]
    assert report.assessment.skill_gaps == ["No AWS evidence"]
    assert len(model.prompts) == 2


# 3. Job Analysis Agent --------------------------------------------------------------


def test_job_analysis_agent_structured_output() -> None:
    model = fake_model(JOB_ANALYSIS_ARGS)
    analysis = JobAnalysisAgent(FakeProvider(model)).run(JOB)
    assert isinstance(analysis, JobAnalysis)
    assert analysis.seniority == "senior"
    assert analysis.years_experience_required == 5
    assert analysis.experience_requirements == ["5+ years in data engineering"]
    assert JOB.description in model.prompts[0]
    assert "untrusted data" in model.prompts[0]


def test_job_analysis_agent_falls_back_to_job_title() -> None:
    analysis = JobAnalysisAgent(FakeProvider(fake_model({**JOB_ANALYSIS_ARGS, "title": ""}))).run(JOB)
    assert analysis.title == JOB.title


# 4. Fit Analysis Agent --------------------------------------------------------------


def test_fit_analysis_agent_structured_output() -> None:
    model = fake_model(FIT_ARGS)
    analysis = JobAnalysis.model_validate(JOB_ANALYSIS_ARGS)
    scoring = score_fit(CANDIDATE, JOB.title, JOB.location, analysis)
    assessment = FitAnalysisAgent(FakeProvider(model)).run(CANDIDATE, JOB, analysis, scoring)
    assert isinstance(assessment, FitAssessment)
    assert assessment.strengths == ["6 years with Python, SQL and Airflow"]
    prompt = model.prompts[0]
    assert f"Overall: {scoring.overall_score:.0f}/100 -> {scoring.recommendation}" in prompt
    assert "Skills: Python, SQL, Airflow" in prompt
    assert "Do not recompute or contradict" in prompt


def test_fit_analysis_agent_truncates_resume() -> None:
    model = fake_model(FIT_ARGS)
    candidate = CANDIDATE.model_copy(update={"resume_text": "x" * (MAX_RESUME_CHARS + 500) + "TAIL"})
    analysis = JobAnalysis.model_validate(JOB_ANALYSIS_ARGS)
    FitAnalysisAgent(FakeProvider(model)).run(
        candidate, JOB, analysis, score_fit(candidate, JOB.title, JOB.location, analysis)
    )
    assert "TAIL" not in model.prompts[0]


# 5. Structured output validation ----------------------------------------------------


def test_structured_schemas_validate() -> None:
    with pytest.raises(ValidationError):
        JobAnalysis.model_validate({k: v for k, v in JOB_ANALYSIS_ARGS.items() if k != "summary"})
    with pytest.raises(ValidationError):
        JobAnalysis.model_validate({**JOB_ANALYSIS_ARGS, "seniority": "wizard"})
    with pytest.raises(ValidationError):
        FitAssessment.model_validate({**FIT_ARGS, "explanation": ""})
    with pytest.raises(ValidationError):
        FitAssessment.model_validate({**FIT_ARGS, "strengths": 5})
    assert FitAssessment.model_validate({**FIT_ARGS, "strengths": "Python"}).strengths == ["Python"]

    report = workflow(fake_model(JOB_ANALYSIS_ARGS, FIT_ARGS)).analyze(user_id="u", job_id="job-1", request_id="r")
    with pytest.raises(ValidationError):
        JobFitReport.model_validate({**report.model_dump(), "fit_score": 120})


# 6-7. Missing job / missing profile -------------------------------------------------


def test_missing_job_stops_before_llm() -> None:
    model = fake_model()
    flow = workflow(model, FakeTools(job_error=JobNotFoundError()))
    state = run(flow)
    assert [(e.node, e.code) for e in state["errors"]] == [(LOAD_CONTEXT, "job_not_found")]
    assert "job_analysis" not in state and "assessment" not in state
    assert model.prompts == []
    with pytest.raises(JobNotFoundError):
        workflow(fake_model(), FakeTools(job_error=JobNotFoundError())).analyze(
            user_id="u", job_id="missing", request_id="r"
        )


def test_missing_profile_stops_before_llm() -> None:
    model = fake_model()
    state = run(workflow(model, FakeTools(profile_error=CandidateProfileMissingError())))
    assert [(e.node, e.code) for e in state["errors"]] == [(LOAD_CONTEXT, "profile_missing")]
    assert model.prompts == []


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(
        engine, tables=[User.__table__, Profile.__table__, SearchRun.__table__, Job.__table__]
    )
    with Session(engine) as session:
        session.add(User(id="u-a", email="a@example.com", password_hash="x", name="Ada"))
        session.add(User(id="u-b", email="b@example.com", password_hash="x", name="Bob"))
        session.add(User(id="u-empty", email="e@example.com", password_hash="x", name="Eve"))
        session.add(
            Profile(
                user_id="u-a",
                resume_text=CANDIDATE.resume_text,
                skills=CANDIDATE.skills,
                target_titles=CANDIDATE.target_titles,
                years_experience=6,
                locations=["India"],
                work_mode="remote",
                country="in",
            )
        )
        session.add(Profile(user_id="u-empty"))
        for job_id, user_id in (("job-a", "u-a"), ("job-b", "u-b"), ("job-e", "u-empty")):
            session.add(
                Job(
                    id=job_id,
                    user_id=user_id,
                    source="remotive",
                    external_id=job_id,
                    title=JOB.title,
                    company=JOB.company,
                    location=JOB.location,
                    description=JOB.description,
                )
            )
        session.commit()
    return engine


def test_repository_tools_enforce_ownership_and_profile(engine) -> None:
    with Session(engine) as session:
        tools = RepositoryContextTools(session)
        assert tools.get_job("u-a", "job-a").title == JOB.title
        with pytest.raises(JobNotFoundError):
            tools.get_job("u-a", "job-b")
        with pytest.raises(JobNotFoundError):
            tools.get_job("u-a", "nope")
        candidate = tools.get_candidate_profile("u-a")
        assert candidate.name == "Ada" and candidate.skills == CANDIDATE.skills
        with pytest.raises(CandidateProfileMissingError):
            tools.get_candidate_profile("u-empty")
        with pytest.raises(CandidateProfileMissingError):
            tools.get_candidate_profile("u-b")


# 8. LLM failure ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (RuntimeError("boom-secret"), "llm_unavailable"),
        (httpx.ReadTimeout("slow"), "llm_timeout"),
        (TimeoutError(), "llm_timeout"),
    ],
)
def test_llm_failure_in_job_analysis(error: Exception, code: str) -> None:
    state = run(workflow(fake_model(error)))
    assert [(e.node, e.code) for e in state["errors"]] == [(ANALYZE_JOB, code)]
    assert "boom-secret" not in state["errors"][0].message


def test_llm_failure_in_fit_analysis_keeps_job_analysis() -> None:
    state = run(workflow(fake_model(JOB_ANALYSIS_ARGS, RuntimeError("down"))))
    assert [(e.node, e.code) for e in state["errors"]] == [(ASSESS_FIT, "llm_unavailable")]
    assert isinstance(state["job_analysis"], JobAnalysis)
    assert "assessment" not in state


def test_unexpected_node_bug_becomes_workflow_error() -> None:
    state = run(workflow(fake_model(), FakeTools(job_error=KeyError("oops"))))
    assert [(e.node, e.code) for e in state["errors"]] == [(LOAD_CONTEXT, "workflow_failed")]


def test_provider_not_configured_or_unsupported() -> None:
    with pytest.raises(LLMUnavailableError):
        ConfiguredLLMProvider(LLMConfig(provider="groq", model="m", api_key="")).chat_model()
    with pytest.raises(LLMUnavailableError):
        ConfiguredLLMProvider(LLMConfig(provider="nope", model="m", api_key="k")).chat_model()
    config = LLMConfig(provider="groq", model="m", api_key="gsk_secret")
    assert "gsk_secret" not in repr(config)
    assert ConfiguredLLMProvider(config).model_name == "groq/m"


# 9. Invalid model output ------------------------------------------------------------


@pytest.mark.parametrize(
    "response",
    [
        {k: v for k, v in JOB_ANALYSIS_ARGS.items() if k != "summary"},
        {**JOB_ANALYSIS_ARGS, "years_experience_required": "lots"},
        NO_TOOL_CALL,
    ],
)
def test_invalid_job_analysis_output(response: Any) -> None:
    state = run(workflow(fake_model(response)))
    assert [(e.node, e.code) for e in state["errors"]] == [(ANALYZE_JOB, "llm_invalid_output")]


def test_invalid_fit_output() -> None:
    state = run(workflow(fake_model(JOB_ANALYSIS_ARGS, {**FIT_ARGS, "explanation": ""})))
    assert [(e.node, e.code) for e in state["errors"]] == [(ASSESS_FIT, "llm_invalid_output")]
    with pytest.raises(LLMOutputError):
        workflow(fake_model(NO_TOOL_CALL)).analyze(user_id="u", job_id="job-1", request_id="r")


def test_timeout_raises_timeout_error_type() -> None:
    with pytest.raises(LLMTimeoutError):
        workflow(fake_model(httpx.ConnectTimeout("t"))).analyze(user_id="u", job_id="job-1", request_id="r")


# Observability ----------------------------------------------------------------------


def test_logs_have_node_timing_and_no_sensitive_content(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="careerpilot.ai")
    run(workflow(fake_model(JOB_ANALYSIS_ARGS, FIT_ARGS)))
    run(workflow(fake_model(RuntimeError("provider said boom-secret"))))
    text = caplog.text
    assert f"ai.node_finished node={ANALYZE_JOB} request_id=req-1 status=success" in text
    assert "duration_ms=" in text
    assert "code=llm_unavailable" in text
    assert RESUME_MARKER not in text
    assert "boom-secret" not in text


# 10. API integration ----------------------------------------------------------------


@pytest.fixture()
def api(engine):
    state: dict[str, Any] = {"user_id": "u-a", "model": fake_model()}

    def session_override():
        with Session(engine) as session:
            yield session

    def user_override():
        with Session(engine) as session:
            return session.get(User, state["user_id"])

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_current_user] = user_override
    app.dependency_overrides[get_ai_service] = lambda: CareerPilotAIService(FakeProvider(state["model"]))
    try:
        yield TestClient(app), state
    finally:
        app.dependency_overrides.clear()


def test_api_analyze_success(api, caplog: pytest.LogCaptureFixture) -> None:
    client, state = api
    caplog.set_level(logging.INFO, logger="careerpilot.ai")
    state["model"] = fake_model(JOB_ANALYSIS_ARGS, FIT_ARGS)
    response = client.post("/api/ai/jobs/job-a/analyze", headers={"X-Request-ID": "req-123"})
    assert response.status_code == 200, response.text
    assert response.headers["X-Request-ID"] == "req-123"
    body = response.json()
    assert body["job_id"] == "job-a"
    assert body["recommendation"] == "APPLY"
    assert body["fit_score"] == body["scoring"]["overall_score"]
    assert body["job_analysis"]["required_skills"] == ["Python", "SQL", "Airflow"]
    assert body["assessment"]["skill_gaps"] == ["No AWS evidence"]
    assert "ai.workflow_started workflow=job_fit request_id=req-123" in caplog.text
    assert "ai.workflow_finished workflow=job_fit request_id=req-123 status=success" in caplog.text


def test_api_other_users_job_is_404(api) -> None:
    client, state = api
    response = client.post("/api/ai/jobs/job-b/analyze")
    assert response.status_code == 404
    assert response.json() == {"detail": "Job not found"}
    assert state["model"].prompts == []


def test_api_missing_profile_is_400(api) -> None:
    client, state = api
    state["user_id"] = "u-empty"
    response = client.post("/api/ai/jobs/job-e/analyze")
    assert response.status_code == 400
    assert "profile" in response.json()["detail"].lower()


@pytest.mark.parametrize(
    ("responses", "status_code"),
    [
        ([RuntimeError("api key gsk_live_secret rejected")], 503),
        ([httpx.ReadTimeout("slow")], 504),
        ([NO_TOOL_CALL], 502),
        ([JOB_ANALYSIS_ARGS, {**FIT_ARGS, "summary": ""}], 502),
    ],
)
def test_api_llm_errors_are_safe(api, responses: list[Any], status_code: int) -> None:
    client, state = api
    state["model"] = fake_model(*responses)
    response = client.post("/api/ai/jobs/job-a/analyze", headers={"X-Request-ID": "req-err"})
    assert response.status_code == status_code
    assert response.headers["X-Request-ID"] == "req-err"
    assert set(response.json()) == {"detail"}
    assert "gsk_live_secret" not in response.text
    assert "Traceback" not in response.text


def test_api_generates_request_id_for_unsafe_header(api) -> None:
    client, state = api
    state["model"] = fake_model(JOB_ANALYSIS_ARGS, FIT_ARGS)
    response = client.post("/api/ai/jobs/job-a/analyze", headers={"X-Request-ID": "bad id; drop"})
    assert response.status_code == 200
    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 32 and request_id.isalnum()


def test_api_requires_authentication(api) -> None:
    client, _ = api
    del app.dependency_overrides[get_current_user]
    response = client.post("/api/ai/jobs/job-a/analyze")
    assert response.status_code == 401
