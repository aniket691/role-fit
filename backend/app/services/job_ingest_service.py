"""Map CanonicalJob onto the current ``jobs`` table.

The table predates the canonical model: it stores the provider in ``source``
and prefixes ``external_id`` with the board for aggregated providers
(e.g. ``source="apify", external_id="linkedin:123"``). Existing rows, the
frontend's source labels and link rules depend on that shape, so it is
reproduced here until the table gains dedicated columns.
"""

from __future__ import annotations

from sqlmodel import Session, select

from backend.app.models import Job
from backend.app.schemas.job import EXTERNAL_ID_MAX, LOCATION_MAX, CanonicalJob


def storage_key(job: CanonicalJob) -> tuple[str, str]:
    """``(jobs.source, jobs.external_id)`` for a canonical job."""
    identifier = job.external_id or job.fingerprint
    if job.source == job.provider:
        return job.provider, identifier[:EXTERNAL_ID_MAX]
    return job.provider, f"{job.source}:{identifier}"[:EXTERNAL_ID_MAX]


def row_values(job: CanonicalJob) -> dict[str, object]:
    return {
        "title": job.title,
        "company": job.company,
        "location": (job.location_label or "")[:LOCATION_MAX],
        "description": job.description,
        "url": job.url,
        "raw": job.raw_metadata,
    }


def upsert_job(session: Session, *, user_id: str, search_run_id: str | None, job: CanonicalJob) -> Job:
    """Insert or refresh the user's row for ``job``. Caller commits."""
    source, external_id = storage_key(job)
    row = session.exec(
        select(Job).where(
            Job.user_id == user_id,
            Job.source == source,
            Job.external_id == external_id,
        )
    ).first()
    values = row_values(job)
    if row is None:
        row = Job(user_id=user_id, source=source, external_id=external_id, **values)
    else:
        for field, value in values.items():
            setattr(row, field, value)
    row.search_run_id = search_run_id
    session.add(row)
    session.flush()
    return row
