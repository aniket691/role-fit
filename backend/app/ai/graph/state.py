from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from pydantic import BaseModel

from backend.app.ai.models import CandidateProfile, FitAnalysis, FitAssessment, JobAnalysis, JobContext


class NodeError(BaseModel):
    node: str
    code: str
    message: str


class JobFitState(TypedDict, total=False):
    """State passed between job fit workflow nodes.

    Inputs: request_id, user_id, job_id. Each node adds its outputs; a failing
    node appends to ``errors`` and the graph stops.
    """

    request_id: str
    user_id: str
    job_id: str
    candidate: CandidateProfile
    job: JobContext
    job_analysis: JobAnalysis
    scoring: FitAnalysis
    assessment: FitAssessment
    errors: Annotated[list[NodeError], operator.add]
