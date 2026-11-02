from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from backend.app.core.exceptions import AppError, NotFoundError
from backend.app.models import Application, ApplySession, Job, Profile, User
from backend.app.models.base import utcnow
from backend.app.repositories.application_repository import ApplicationRepository
from backend.app.repositories.apply_session_repository import ApplySessionRepository
from backend.app.repositories.job_repository import JobRepository
from backend.app.repositories.profile_repository import ProfileRepository
from backend.app.schemas.apply_session import ApplyConfirmIn, ApplyFilledIn

IMPORTANT_FIELDS = (
    "full_name",
    "email",
    "phone",
    "salary_expectation",
    "work_authorization",
    "needs_visa_sponsorship",
    "notice_period_days",
    "cover_letter",
    "resume_text",
)

FIELD_LABELS = {
    "full_name": "Full name",
    "email": "Email",
    "phone": "Phone",
    "linkedin_url": "LinkedIn URL",
    "portfolio_url": "Portfolio URL",
    "salary_expectation": "Salary expectation",
    "currency": "Currency",
    "work_authorization": "Work authorization",
    "needs_visa_sponsorship": "Needs visa sponsorship",
    "notice_period_days": "Notice period (days)",
    "city": "City",
    "country": "Country",
    "cover_letter": "Cover letter",
    "resume_text": "Resume text",
}

FILL_TOKEN_TTL_MINUTES = 10


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value).strip()


def _propose_answers(user: User, profile: Profile, application: Application | None) -> dict[str, Any]:
    defaults = dict(profile.application_defaults or {})
    city = _str(defaults.get("city"))
    if not city and profile.locations:
        city = profile.locations[0]
    country = _str(defaults.get("country")) or profile.country or ""
    return {
        "full_name": _str(defaults.get("full_name")) or user.name or "",
        "email": _str(defaults.get("email")) or user.email or "",
        "phone": _str(defaults.get("phone")),
        "linkedin_url": _str(defaults.get("linkedin_url")),
        "portfolio_url": _str(defaults.get("portfolio_url")),
        "salary_expectation": _str(defaults.get("salary_expectation")),
        "currency": _str(defaults.get("currency")) or "USD",
        "work_authorization": _str(defaults.get("work_authorization")),
        "needs_visa_sponsorship": _str(defaults.get("needs_visa_sponsorship")),
        "notice_period_days": _str(defaults.get("notice_period_days")),
        "city": city,
        "country": country,
        "cover_letter": (application.cover_letter if application else "") or "",
        "resume_text": profile.resume_text or "",
        "resume_bullets": list(application.resume_bullets) if application and application.resume_bullets else [],
    }


def _fields_needing_confirmation(answers: dict[str, Any]) -> list[str]:
    needed: list[str] = []
    for key in IMPORTANT_FIELDS:
        needed.append(key)
        # Empty important values are especially urgent but still listed once.
        _ = _str(answers.get(key))
    # Also flag other empty contact helpers that are usually asked.
    for key in ("linkedin_url", "city", "country"):
        if not _str(answers.get(key)) and key not in needed:
            needed.append(key)
    return needed


def serialize_session(
    session: ApplySession,
    job: Job | None = None,
    *,
    fill_token: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": session.id,
        "job_id": session.job_id,
        "application_id": session.application_id,
        "status": session.status,
        "proposed_answers": session.proposed_answers or {},
        "confirmed_answers": session.confirmed_answers or {},
        "fields_needing_confirmation": session.fields_needing_confirmation or [],
        "field_labels": FIELD_LABELS,
        "expires_at": session.expires_at.isoformat() if session.expires_at else None,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
        "fill_report": session.fill_report or {},
        "job": None
        if not job
        else {
            "id": job.id,
            "title": job.title,
            "company": job.company,
            "url": job.url,
            "location": job.location,
        },
    }
    if fill_token:
        payload["fill_token"] = fill_token
    return payload


def create_apply_session(
    sessions: ApplySessionRepository,
    jobs: JobRepository,
    profiles: ProfileRepository,
    applications: ApplicationRepository,
    user: User,
    job_id: str,
) -> dict[str, Any]:
    job = jobs.get(job_id)
    if not job or job.user_id != user.id:
        raise NotFoundError("Job not found")
    if not job.url or "glassdoor." in job.url.lower():
        raise AppError("This listing has no openable external apply URL")

    profile = profiles.ensure(user.id)
    application = applications.get_for_job(user.id, job.id)
    proposed = _propose_answers(user, profile, application)
    needing = _fields_needing_confirmation(proposed)

    session = ApplySession(
        user_id=user.id,
        job_id=job.id,
        application_id=application.id if application else None,
        status="awaiting_confirmation",
        proposed_answers=proposed,
        confirmed_answers={},
        fields_needing_confirmation=needing,
        expires_at=utcnow() + timedelta(minutes=FILL_TOKEN_TTL_MINUTES * 6),
    )
    sessions.add(session)
    sessions.session.commit()
    sessions.session.refresh(session)
    return serialize_session(session, job)


def get_apply_session(
    sessions: ApplySessionRepository,
    jobs: JobRepository,
    user: User,
    session_id: str,
) -> dict[str, Any]:
    session = sessions.get(session_id)
    if not session or session.user_id != user.id:
        raise NotFoundError("Apply session not found")
    job = jobs.get(session.job_id)
    return serialize_session(session, job)


def confirm_apply_session(
    sessions: ApplySessionRepository,
    jobs: JobRepository,
    profiles: ProfileRepository,
    applications: ApplicationRepository,
    user: User,
    session_id: str,
    payload: ApplyConfirmIn,
) -> dict[str, Any]:
    session = sessions.get(session_id)
    if not session or session.user_id != user.id:
        raise NotFoundError("Apply session not found")
    if session.status not in {"awaiting_confirmation", "confirmed"}:
        raise AppError(f"Session cannot be confirmed (status={session.status})")

    answers = dict(session.proposed_answers or {})
    answers.update({key: _str(value) if key != "resume_bullets" else value for key, value in (payload.answers or {}).items()})

    missing = [key for key in ("full_name", "email") if not _str(answers.get(key))]
    if missing:
        raise AppError(f"Confirm required fields: {', '.join(missing)}")

    token = secrets.token_urlsafe(32)
    session.confirmed_answers = answers
    session.status = "confirmed"
    session.fill_token_hash = _hash_token(token)
    session.fill_token_used = False
    session.expires_at = utcnow() + timedelta(minutes=FILL_TOKEN_TTL_MINUTES)
    session.updated_at = utcnow()

    if payload.save_as_defaults:
        profile = profiles.ensure(user.id)
        defaults = dict(profile.application_defaults or {})
        for key in (
            "full_name",
            "email",
            "phone",
            "linkedin_url",
            "portfolio_url",
            "salary_expectation",
            "currency",
            "work_authorization",
            "needs_visa_sponsorship",
            "notice_period_days",
            "city",
            "country",
        ):
            if key in answers:
                defaults[key] = _str(answers.get(key))
        profile.application_defaults = defaults
        profile.updated_at = utcnow()
        profiles.add(profile)

    job = jobs.get(session.job_id)
    application = applications.get_for_job(user.id, session.job_id)
    if not application:
        application = Application(
            user_id=user.id,
            job_id=session.job_id,
            status="ready",
            cover_letter=_str(answers.get("cover_letter")),
            resume_bullets=list(answers.get("resume_bullets") or []),
            events=[
                {
                    "type": "apply_confirmed",
                    "message": "Important fields confirmed. Open the posting and use the extension to autofill.",
                    "at": utcnow().isoformat(),
                }
            ],
        )
        applications.add(application)
    else:
        if _str(answers.get("cover_letter")):
            application.cover_letter = _str(answers.get("cover_letter"))
        application.status = "ready" if application.status in {"saved", "generating", "ready"} else application.status
        events = list(application.events or [])
        events.append(
            {
                "type": "apply_confirmed",
                "message": "Important fields confirmed for external autofill.",
                "at": utcnow().isoformat(),
            }
        )
        application.events = events
        application.updated_at = utcnow()
        applications.add(application)

    sessions.session.flush()
    session.application_id = application.id
    sessions.add(session)
    sessions.session.commit()
    sessions.session.refresh(session)
    return serialize_session(session, job, fill_token=token)


def fill_payload(sessions: ApplySessionRepository, jobs: JobRepository, token: str) -> dict[str, Any]:
    if not token or not token.strip():
        raise AppError("Missing fill token", status_code=401)
    session = sessions.get_by_token_hash(_hash_token(token.strip()))
    if not session:
        raise NotFoundError("Invalid or expired fill token")
    if session.status not in {"confirmed", "filled"}:
        raise AppError("Apply session is not ready to fill")
    if session.expires_at and session.expires_at < utcnow():
        session.status = "expired"
        session.updated_at = utcnow()
        sessions.add(session)
        sessions.session.commit()
        raise AppError("Fill token expired")

    # Token stays reusable until expiry so LinkedIn → company ATS navigation still works.
    job = jobs.get(session.job_id)
    answers = session.confirmed_answers or {}
    return {
        "session_id": session.id,
        "job": None
        if not job
        else {
            "id": job.id,
            "title": job.title,
            "company": job.company,
            "url": job.url,
            "location": job.location,
        },
        "answers": answers,
        "important_fields": list(IMPORTANT_FIELDS),
        "field_labels": FIELD_LABELS,
        "expires_at": session.expires_at.isoformat() if session.expires_at else None,
    }


def mark_filled(
    sessions: ApplySessionRepository,
    jobs: JobRepository,
    token: str | None,
    session_id: str | None,
    payload: ApplyFilledIn,
    user: User | None = None,
) -> dict[str, Any]:
    session: ApplySession | None = None
    if token:
        session = sessions.get_by_token_hash(_hash_token(token.strip()))
    elif session_id and user:
        session = sessions.get(session_id)
        if session and session.user_id != user.id:
            session = None
    if not session:
        raise NotFoundError("Apply session not found")

    session.fill_report = {
        "filled_fields": list(payload.filled_fields or []),
        "skipped_fields": list(payload.skipped_fields or []),
        "unmapped_fields": list(payload.unmapped_fields or []),
        "notes": payload.notes or "",
        "at": utcnow().isoformat(),
    }
    session.status = "filled"
    session.fill_token_used = True
    session.updated_at = utcnow()
    sessions.add(session)
    sessions.session.commit()
    sessions.session.refresh(session)
    job = jobs.get(session.job_id)
    return serialize_session(session, job)
