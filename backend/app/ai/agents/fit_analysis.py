from __future__ import annotations

from backend.app.ai.agents.base import invoke_structured
from backend.app.ai.llm import ChatModelProvider
from backend.app.ai.models import CandidateProfile, FitAnalysis, FitAssessment, JobAnalysis, JobContext
from backend.app.ai.prompts.fit_analysis import FIT_ANALYSIS_PROMPT

MAX_RESUME_CHARS = 4_000


def _join(items: list[str]) -> str:
    return ", ".join(items) if items else "none"


def _candidate_block(candidate: CandidateProfile) -> str:
    return "\n".join(
        [
            f"Target titles: {_join(candidate.target_titles)}",
            f"Skills: {_join(candidate.skills)}",
            f"Years of experience: {candidate.years_experience:g}",
            f"Preferred locations: {_join(candidate.locations)}",
            f"Preferred work mode: {candidate.work_mode}",
            "Resume excerpt:",
            candidate.resume_text[:MAX_RESUME_CHARS] or "(no resume text)",
        ]
    )


def _job_block(job: JobContext) -> str:
    return f"Title: {job.title}\nCompany: {job.company or 'unknown'}\nLocation: {job.location or 'unknown'}"


def _analysis_block(analysis: JobAnalysis) -> str:
    return analysis.model_dump_json(
        include={
            "summary",
            "seniority",
            "work_mode",
            "required_skills",
            "preferred_skills",
            "experience_requirements",
            "years_experience_required",
            "education_requirements",
            "qualifications",
        }
    )


def _scoring_block(scoring: FitAnalysis) -> str:
    return "\n".join(
        [
            f"Overall: {scoring.overall_score:.0f}/100 -> {scoring.recommendation}",
            f"Skills {scoring.skill_match_score:.0f}, experience {scoring.experience_match_score:.0f}, "
            f"role {scoring.role_match_score:.0f}, education {scoring.education_match_score:.0f}, "
            f"location {scoring.location_match_score:.0f}",
            f"Matched skills: {_join(scoring.matched_skills)}",
            f"Missing required skills: {_join(scoring.missing_required_skills)}",
            f"Missing preferred skills: {_join(scoring.missing_preferred_skills)}",
            f"Experience note: {scoring.experience_assessment}",
        ]
    )


class FitAnalysisAgent:
    """Explains how a candidate fits an analysed job, around the deterministic score."""

    name = "fit_analysis"

    def __init__(self, provider: ChatModelProvider) -> None:
        self.provider = provider

    def run(
        self,
        candidate: CandidateProfile,
        job: JobContext,
        analysis: JobAnalysis,
        scoring: FitAnalysis,
    ) -> FitAssessment:
        return invoke_structured(
            self.provider,
            FIT_ANALYSIS_PROMPT,
            FitAssessment,
            {
                "candidate": _candidate_block(candidate),
                "job": _job_block(job),
                "job_analysis": _analysis_block(analysis),
                "scoring": _scoring_block(scoring),
            },
            agent=self.name,
        )
