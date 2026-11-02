from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session

from backend.app.core.dependencies import get_current_user, get_optional_user
from backend.app.db.session import get_session
from backend.app.models import User
from backend.app.repositories.application_repository import ApplicationRepository
from backend.app.repositories.apply_session_repository import ApplySessionRepository
from backend.app.repositories.job_repository import JobRepository
from backend.app.repositories.profile_repository import ProfileRepository
from backend.app.schemas import ApplyConfirmIn, ApplyFilledIn
from backend.app.services import apply_session_service

router = APIRouter(tags=["apply-sessions"])


@router.post("/api/jobs/{job_id}/apply-session", status_code=201)
def create_apply_session(
    job_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return apply_session_service.create_apply_session(
        ApplySessionRepository(session),
        JobRepository(session),
        ProfileRepository(session),
        ApplicationRepository(session),
        user,
        job_id,
    )


@router.get("/api/apply-sessions/fill")
def fill_apply_session(
    token: str = Query(...),
    session: Session = Depends(get_session),
):
    """Public to the extension — authenticated by single-use fill token."""
    return apply_session_service.fill_payload(
        ApplySessionRepository(session),
        JobRepository(session),
        token,
    )


@router.get("/api/apply-sessions/{session_id}")
def get_apply_session(
    session_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return apply_session_service.get_apply_session(
        ApplySessionRepository(session),
        JobRepository(session),
        user,
        session_id,
    )


@router.post("/api/apply-sessions/{session_id}/confirm")
def confirm_apply_session(
    session_id: str,
    payload: ApplyConfirmIn,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return apply_session_service.confirm_apply_session(
        ApplySessionRepository(session),
        JobRepository(session),
        ProfileRepository(session),
        ApplicationRepository(session),
        user,
        session_id,
        payload,
    )


@router.post("/api/apply-sessions/filled")
def report_filled(
    payload: ApplyFilledIn,
    token: str | None = Query(default=None),
    session_id: str | None = Query(default=None),
    user: User | None = Depends(get_optional_user),
    session: Session = Depends(get_session),
):
    return apply_session_service.mark_filled(
        ApplySessionRepository(session),
        JobRepository(session),
        token or payload.token,
        session_id or payload.session_id,
        payload,
        user,
    )
