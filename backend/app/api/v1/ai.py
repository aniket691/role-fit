from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, Header, Response
from sqlmodel import Session

from backend.app.ai.models import JobFitReport
from backend.app.core.dependencies import get_current_user
from backend.app.core.exceptions import AppError
from backend.app.db.session import get_session
from backend.app.models import User
from backend.app.services.ai_service import CareerPilotAIService, get_ai_service

router = APIRouter(prefix="/api/ai", tags=["ai"])

_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _request_id(header: str | None) -> str:
    if header and _REQUEST_ID.match(header):
        return header
    return uuid.uuid4().hex


@router.post("/jobs/{job_id}/analyze", response_model=JobFitReport)
def analyze_job(
    job_id: str,
    response: Response,
    x_request_id: str | None = Header(default=None),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    ai: CareerPilotAIService = Depends(get_ai_service),
):
    request_id = _request_id(x_request_id)
    response.headers["X-Request-ID"] = request_id
    try:
        return ai.analyze_job(session, user, job_id, request_id=request_id)
    except AppError as exc:
        exc.headers = {**(exc.headers or {}), "X-Request-ID": request_id}
        raise
