from __future__ import annotations

from backend.app.ai.agents.base import invoke_structured
from backend.app.ai.llm import ChatModelProvider
from backend.app.ai.models import JobAnalysis, JobContext
from backend.app.ai.prompts.job_analysis import JOB_ANALYSIS_PROMPT

MAX_DESCRIPTION_CHARS = 12_000


class JobAnalysisAgent:
    """Interprets a job posting into structured requirements."""

    name = "job_analysis"

    def __init__(self, provider: ChatModelProvider) -> None:
        self.provider = provider

    def run(self, job: JobContext) -> JobAnalysis:
        analysis = invoke_structured(
            self.provider,
            JOB_ANALYSIS_PROMPT,
            JobAnalysis,
            {
                "title": job.title or "(not given)",
                "company": job.company or "(not given)",
                "location": job.location or "(not given)",
                "description": job.description[:MAX_DESCRIPTION_CHARS] or "(no description provided)",
            },
            agent=self.name,
        )
        if not analysis.title and job.title:
            analysis = analysis.model_copy(update={"title": job.title})
        return analysis
