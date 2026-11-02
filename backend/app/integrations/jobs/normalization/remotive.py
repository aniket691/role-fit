from __future__ import annotations

from typing import Any

from backend.app.integrations.jobs.normalization.base import assemble_job, require_mapping
from backend.app.integrations.jobs.normalization.fields import (
    parse_employment_type,
    parse_salary_text,
)
from backend.app.schemas.job import CanonicalJob, WorkMode


class RemotiveNormalizer:
    """Remotive ``/api/remote-jobs`` records. Every Remotive listing is remote;
    ``candidate_required_location`` is the region the hire must live in."""

    provider = "remotive"

    def normalize(self, record: Any) -> CanonicalJob:
        item = require_mapping(record)
        return assemble_job(
            provider=self.provider,
            source=self.provider,
            record=item,
            external_id=item.get("id"),
            title=item.get("title"),
            company=item.get("company_name"),
            description=item.get("description"),
            location=item.get("candidate_required_location"),
            work_mode=WorkMode.REMOTE,
            employment_type=parse_employment_type(item.get("job_type")),
            salary=parse_salary_text(item.get("salary")),
            source_url=item.get("url"),
            posted_at=item.get("publication_date"),
            skills=item.get("tags"),
        )
