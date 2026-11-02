from __future__ import annotations

import httpx

from backend.app.ai.models import CandidateProfile
from backend.app.integrations.jobs.base import muse_category
from backend.app.integrations.jobs.normalization import MuseNormalizer, normalize_records
from backend.app.schemas.job import CanonicalJob


class MuseProvider:
    """https://www.themuse.com/developers/api/v2 — public, no API key required."""

    def search(self, profile: CandidateProfile, *, limit: int = 20) -> list[CanonicalJob]:
        params: list[tuple[str, str]] = [
            ("page", "0"),
            ("descending", "true"),
            ("category", muse_category(profile)),
        ]
        if profile.work_mode == "remote":
            params.append(("location", "Flexible / Remote"))
        elif profile.locations:
            params.append(("location", profile.locations[0]))

        results = self._fetch(params)
        if not results and profile.locations:
            results = self._fetch([("page", "0"), ("descending", "true"), ("category", muse_category(profile))])

        return normalize_records(MuseNormalizer(), results)[:limit]

    def _fetch(self, params: list[tuple[str, str]]) -> list[dict]:
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            response = client.get("https://www.themuse.com/api/public/jobs", params=params)
            response.raise_for_status()
            payload = response.json()
        return list(payload.get("results") or [])
