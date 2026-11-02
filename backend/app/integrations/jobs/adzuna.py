from __future__ import annotations

import httpx

from backend.app.ai.models import CandidateProfile
from backend.app.integrations.jobs.base import query_parts
from backend.app.integrations.jobs.normalization import AdzunaNormalizer, normalize_records
from backend.app.schemas.job import CanonicalJob


class AdzunaProvider:
    """https://developer.adzuna.com/"""

    def __init__(self, app_id: str, app_key: str) -> None:
        self.app_id = app_id.strip()
        self.app_key = app_key.strip()

    def search(self, profile: CandidateProfile, *, limit: int = 20) -> list[CanonicalJob]:
        if not self.app_id or not self.app_key:
            raise RuntimeError(
                "ADZUNA_APP_ID and ADZUNA_APP_KEY are required. "
                "Get free keys at https://developer.adzuna.com/"
            )

        country = (profile.country or "us").strip().lower()[:2]
        what = ", ".join(query_parts(profile)) or "software engineer"
        where = profile.locations[0] if profile.locations else ""
        params = {
            "app_id": self.app_id,
            "app_key": self.app_key,
            "results_per_page": min(max(limit, 1), 50),
            "what": what,
            "content-type": "application/json",
        }
        if where:
            params["where"] = where
        if profile.work_mode == "remote":
            params["what"] = f"{what} remote"

        url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1"
        with httpx.Client(timeout=30.0) as client:
            response = client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()

        return normalize_records(AdzunaNormalizer(), payload.get("results"))[:limit]
