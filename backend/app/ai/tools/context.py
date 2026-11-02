"""Read-only application data access for the AI layer.

Graph nodes call these tools; agents never receive a database session.
"""

from __future__ import annotations

from typing import Protocol

from sqlmodel import Session

from backend.app.ai.errors import CandidateProfileMissingError, JobNotFoundError
from backend.app.ai.models import CandidateProfile, JobContext
from backend.app.models import Profile
from backend.app.repositories.job_repository import JobRepository
from backend.app.repositories.profile_repository import ProfileRepository
from backend.app.repositories.user_repository import UserRepository

WORK_MODES = {"on-site", "remote", "hybrid"}


class ContextTools(Protocol):
    def get_job(self, user_id: str, job_id: str) -> JobContext:
        ...

    def get_candidate_profile(self, user_id: str) -> CandidateProfile:
        ...


def candidate_from_profile(profile: Profile, name: str = "") -> CandidateProfile:
    return CandidateProfile(
        name=name,
        resume_text=profile.resume_text or "",
        target_titles=list(profile.target_titles or []),
        skills=list(profile.skills or []),
        years_experience=profile.years_experience or 0.0,
        locations=list(profile.locations or []),
        work_mode=profile.work_mode if profile.work_mode in WORK_MODES else "hybrid",
        country=profile.country or "us",
    )


class RepositoryContextTools:
    def __init__(self, session: Session) -> None:
        self._jobs = JobRepository(session)
        self._profiles = ProfileRepository(session)
        self._users = UserRepository(session)

    def get_job(self, user_id: str, job_id: str) -> JobContext:
        """The user's job; another user's job is reported as not found."""
        job = self._jobs.get(job_id)
        if job is None or job.user_id != user_id:
            raise JobNotFoundError(f"job {job_id} not found for user")
        return JobContext(
            id=job.id,
            title=job.title or "",
            company=job.company or "",
            location=job.location or "",
            description=job.description or "",
            source=job.source or "",
        )

    def get_candidate_profile(self, user_id: str) -> CandidateProfile:
        profile = self._profiles.get_by_user(user_id)
        if profile is None or not (
            (profile.resume_text or "").strip() or profile.skills or profile.target_titles
        ):
            raise CandidateProfileMissingError("profile missing or empty")
        user = self._users.get(user_id)
        return candidate_from_profile(profile, user.name if user else "")
