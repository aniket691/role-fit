from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from backend.app.integrations.jobs.normalization.base import assemble_job, require_mapping
from backend.app.integrations.jobs.normalization.fields import clean_text, parse_employment_type
from backend.app.schemas.job import CanonicalJob


def _names(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    names = (clean_text(item.get("name")) for item in value if isinstance(item, Mapping))
    return [name for name in names if name]


class MuseNormalizer:
    """The Muse ``/api/public/jobs`` records. Muse exposes no salary data."""

    provider = "muse"

    def normalize(self, record: Any) -> CanonicalJob:
        item = require_mapping(record)
        company = item.get("company")
        refs = item.get("refs")
        locations = _names(item.get("locations"))
        return assemble_job(
            provider=self.provider,
            source=self.provider,
            record=item,
            external_id=item.get("id"),
            title=item.get("name"),
            company=company.get("name") if isinstance(company, Mapping) else None,
            description=item.get("contents"),
            location=locations[0] if locations else None,
            employment_type=parse_employment_type(_names(item.get("levels"))),
            source_url=refs.get("landing_page") if isinstance(refs, Mapping) else None,
            posted_at=item.get("publication_date"),
        )
