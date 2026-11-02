from __future__ import annotations

from typing import Any

from backend.app.integrations.jobs.apify.adapters import BLOCKED_PLATFORMS
from backend.app.integrations.jobs.normalization import ApifyNormalizer, JobNormalizationError
from backend.app.schemas.job import CanonicalJob


def _is_blocked(job: CanonicalJob) -> bool:
    if job.source in BLOCKED_PLATFORMS:
        return True
    return any(
        f"{platform}." in (url or "").lower()
        for platform in BLOCKED_PLATFORMS
        for url in (job.application_url, job.source_url)
    )


def map_apify_record(item: Any, *, actor: str) -> CanonicalJob | None:
    """Normalize one Apify dataset record; ``None`` if invalid or from a blocked board."""
    try:
        job = ApifyNormalizer(actor).normalize(item)
    except JobNormalizationError:
        return None
    return None if _is_blocked(job) else job


# Backward-compatible name used by earlier tests.
normalize_item = map_apify_record
