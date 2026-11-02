from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

from backend.app.integrations.jobs.normalization.base import assemble_job, require_mapping
from backend.app.integrations.jobs.normalization.fields import (
    NO_SALARY,
    SalaryRange,
    first_text,
    first_value,
    normalize_salary,
    parse_employment_type,
    parse_salary_text,
    parse_work_mode,
    slug,
)
from backend.app.schemas.job import CanonicalJob, WorkMode

KNOWN_BOARDS = (
    "linkedin",
    "indeed",
    "glassdoor",
    "ziprecruiter",
    "monster",
    "naukri",
    "wellfound",
    "dice",
    "simplyhired",
)

TITLE_KEYS = ("job_title", "title", "jobTitle", "name", "position")
COMPANY_KEYS = ("company_name", "company", "companyName", "employer")
LOCATION_KEYS = ("location", "jobLocation", "formattedLocation")
DESCRIPTION_KEYS = ("description", "jobDescription", "descriptionText", "text", "snippet")
EXTERNAL_ID_KEYS = ("id", "job_id", "jobId", "jobKey", "external_id", "guid")
APPLICATION_URL_KEYS = ("apply_url", "applyUrl", "application_url", "applicationUrl")
SOURCE_URL_KEYS = ("job_url", "jobUrl", "url", "link", "source_url")
WORK_MODE_KEYS = ("work_mode", "workMode", "workplace_type", "workplaceType", "remote_type")
EMPLOYMENT_KEYS = (
    "job_type",
    "jobType",
    "employment_type",
    "employmentType",
    "contract_type",
    "contractType",
)
POSTED_KEYS = (
    "date_posted",
    "datePosted",
    "posted_at",
    "postedAt",
    "published_at",
    "publishedAt",
    "listed_at",
    "postedDate",
)


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return value is True or value == 1


def _board_from_url(*urls: str) -> str:
    for url in urls:
        host = urlparse(url).netloc.lower() if url else ""
        for board in KNOWN_BOARDS:
            if board in host:
                return board
    return ""


def _actor_name(actor: str) -> str:
    return actor.strip().lower().replace("~", "/").rsplit("/", 1)[-1]


class ApifyNormalizer:
    """Dataset records from Apify Store job actors.

    Actors disagree on field names, so each canonical field is read from a
    list of known aliases. ``source`` is the board the actor scraped: the
    record's own platform field, else the listing URL host, else the actor.
    """

    provider = "apify"

    def __init__(self, actor: str) -> None:
        self.actor = actor

    def normalize(self, record: Any) -> CanonicalJob:
        item = require_mapping(record)
        application_url = first_text(item, *APPLICATION_URL_KEYS)
        source_url = first_text(item, *SOURCE_URL_KEYS)
        source = self._source(item, source_url, application_url)
        remote_flag = first_value(item, "is_remote", "isRemote", "remote")
        return assemble_job(
            provider=self.provider,
            source=source,
            record=item,
            external_id=first_value(item, *EXTERNAL_ID_KEYS),
            title=first_text(item, *TITLE_KEYS),
            company=first_text(item, *COMPANY_KEYS),
            description=first_text(item, *DESCRIPTION_KEYS),
            location=first_text(item, *LOCATION_KEYS),
            country=first_text(item, "country_code", "countryCode", "country"),
            work_mode=(
                WorkMode.REMOTE
                if _truthy(remote_flag)
                else parse_work_mode(first_text(item, *WORK_MODE_KEYS))
            ),
            employment_type=parse_employment_type(first_text(item, *EMPLOYMENT_KEYS)),
            salary=self._salary(item),
            application_url=application_url,
            source_url=source_url,
            posted_at=first_value(item, *POSTED_KEYS),
            skills=first_value(item, "skills", "job_skills"),
        )

    def _source(self, item: Mapping[str, Any], *urls: str) -> str:
        platform = first_text(item, "platform", "source", "site")
        if "://" in platform:
            platform = _board_from_url(platform)
        return (
            slug(platform)
            or _board_from_url(*urls)
            or slug(_actor_name(self.actor))
            or self.provider
        )

    @staticmethod
    def _salary(item: Mapping[str, Any]) -> SalaryRange:
        low = first_value(item, "salary_min", "min_amount", "salaryMin", "minSalary")
        high = first_value(item, "salary_max", "max_amount", "salaryMax", "maxSalary")
        interval = first_text(item, "salary_interval", "interval", "salaryPeriod", "pay_period")
        if low is not None or high is not None:
            if interval and interval.lower() not in {"yearly", "year", "annual", "annually"}:
                return NO_SALARY
            currency = first_text(item, "salary_currency", "currency", "salaryCurrency")
            return normalize_salary(low, high, currency)
        return parse_salary_text(first_text(item, "salary", "salary_text", "salaryText", "compensation"))
