from __future__ import annotations

import httpx

from backend.app.ai.models import CandidateProfile
from backend.app.integrations.jobs.base import search_text
from backend.app.integrations.jobs.normalization import RemotiveNormalizer, normalize_records
from backend.app.schemas.job import CanonicalJob


class RemotiveProvider:
    """https://remotive.com/api/remote-jobs — public, no API key."""

    def search(self, profile: CandidateProfile, *, limit: int = 20) -> list[CanonicalJob]:
        params = {"search": search_text(profile), "limit": min(max(limit, 1), 50)}
        with httpx.Client(timeout=30.0) as client:
            response = client.get("https://remotive.com/api/remote-jobs", params=params)
            response.raise_for_status()
            payload = response.json()

        return normalize_records(RemotiveNormalizer(), payload.get("jobs"))[:limit]
