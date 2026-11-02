from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from typing import Any, Protocol

from pydantic import ValidationError

from backend.app.integrations.jobs.normalization.fields import (
    NO_SALARY,
    SalaryRange,
    clip,
    country_code,
    normalize_company,
    normalize_external_id,
    normalize_skills,
    normalize_title,
    normalize_url,
    parse_datetime,
    parse_location,
    parse_work_mode,
    plain_text,
)
from backend.app.schemas.job import (
    COMPANY_MAX,
    LOCATION_MAX,
    TITLE_MAX,
    CanonicalJob,
    EmploymentType,
    WorkMode,
)

logger = logging.getLogger(__name__)


class JobNormalizationError(ValueError):
    """A raw provider record cannot become a valid CanonicalJob."""


class JobNormalizer(Protocol):
    provider: str

    def normalize(self, record: Any) -> CanonicalJob:
        ...


def require_mapping(record: Any) -> Mapping[str, Any]:
    if not isinstance(record, Mapping):
        raise JobNormalizationError(f"expected an object, got {type(record).__name__}")
    return record


def assemble_job(
    *,
    provider: str,
    source: str,
    record: Mapping[str, Any],
    external_id: Any,
    title: Any,
    company: Any = None,
    description: Any = None,
    location: Any = None,
    country: Any = None,
    work_mode: WorkMode = WorkMode.UNKNOWN,
    employment_type: EmploymentType = EmploymentType.UNKNOWN,
    salary: SalaryRange = NO_SALARY,
    application_url: Any = None,
    source_url: Any = None,
    posted_at: Any = None,
    skills: Any = None,
) -> CanonicalJob:
    """Apply shared field rules to values a provider normalizer extracted.

    Work mode precedence: explicit provider signal, then location text, then a
    title suffix such as ``- Remote``.
    """
    clean_title, title_mode = normalize_title(title)
    if not clean_title:
        raise JobNormalizationError("missing title")
    place = parse_location(location)
    salary_min, salary_max, salary_currency = salary
    try:
        return CanonicalJob(
            provider=provider,
            source=source,
            external_id=normalize_external_id(external_id),
            title=clip(clean_title, TITLE_MAX),
            company=clip(normalize_company(company), COMPANY_MAX),
            description=plain_text(description),
            location=clip(place.location, LOCATION_MAX),
            country=country_code(country) or place.country,
            work_mode=parse_work_mode(work_mode, place.work_mode, title_mode),
            employment_type=employment_type,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=salary_currency,
            application_url=normalize_url(application_url),
            source_url=normalize_url(source_url),
            posted_at=parse_datetime(posted_at),
            skills=normalize_skills(skills),
            raw_metadata=dict(record),
        )
    except ValidationError as exc:
        raise JobNormalizationError(str(exc)) from exc


def normalize_records(normalizer: JobNormalizer, records: Iterable[Any] | None) -> list[CanonicalJob]:
    """Normalize a batch, skipping (and logging) records that cannot be normalized."""
    jobs: list[CanonicalJob] = []
    rejected = 0
    for record in records or []:
        try:
            jobs.append(normalizer.normalize(record))
        except JobNormalizationError as exc:
            rejected += 1
            logger.debug("jobs.normalize_rejected provider=%s reason=%s", normalizer.provider, exc)
    if rejected:
        logger.info(
            "jobs.normalize_skipped provider=%s rejected=%s accepted=%s",
            normalizer.provider,
            rejected,
            len(jobs),
        )
    return jobs
