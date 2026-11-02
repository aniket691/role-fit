from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ManualJobIn(BaseModel):
    company_name: str
    job_description: str
    title: str = ""
    location: str = ""


class WorkMode(str, Enum):
    REMOTE = "REMOTE"
    HYBRID = "HYBRID"
    ONSITE = "ONSITE"
    UNKNOWN = "UNKNOWN"


class EmploymentType(str, Enum):
    FULL_TIME = "FULL_TIME"
    PART_TIME = "PART_TIME"
    CONTRACT = "CONTRACT"
    INTERNSHIP = "INTERNSHIP"
    TEMPORARY = "TEMPORARY"
    UNKNOWN = "UNKNOWN"


TITLE_MAX = 512
COMPANY_MAX = 255
LOCATION_MAX = 255
EXTERNAL_ID_MAX = 255
SLUG_MAX = 64

_SLUG = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_COUNTRY = re.compile(r"^[a-z]{2}$")


def is_http_url(value: str) -> bool:
    if not value or any(ch.isspace() for ch in value):
        return False
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


class CanonicalJob(BaseModel):
    """Provider-agnostic job posting produced by the normalization layer.

    ``provider`` is the integration that fetched the posting (remotive, muse,
    adzuna, apify); ``source`` is the board it was published on. They match for
    direct APIs and differ for aggregators (apify -> linkedin/indeed).
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    provider: str = Field(max_length=SLUG_MAX)
    source: str = Field(max_length=SLUG_MAX)
    external_id: str | None = Field(default=None, max_length=EXTERNAL_ID_MAX)

    title: str = Field(max_length=TITLE_MAX)
    company: str = Field(default="", max_length=COMPANY_MAX)
    description: str = ""

    location: str | None = Field(default=None, max_length=LOCATION_MAX)
    country: str | None = None
    work_mode: WorkMode = WorkMode.UNKNOWN
    employment_type: EmploymentType = EmploymentType.UNKNOWN

    salary_min: float | None = Field(default=None, gt=0)
    salary_max: float | None = Field(default=None, gt=0)
    salary_currency: str | None = None

    application_url: str | None = None
    source_url: str | None = None

    posted_at: datetime | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    skills: list[str] = Field(default_factory=list)
    raw_metadata: dict[str, Any] = Field(default_factory=dict, repr=False)

    @field_validator("provider", "source")
    @classmethod
    def _slug(cls, value: str) -> str:
        value = value.lower()
        if not _SLUG.match(value):
            raise ValueError("must be a lowercase slug")
        return value

    @field_validator("external_id", "location", mode="after")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("title")
    @classmethod
    def _title_present(cls, value: str) -> str:
        if not any(ch.isalnum() for ch in value):
            raise ValueError("title must not be empty")
        return value

    @field_validator("country")
    @classmethod
    def _country_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.lower()
        if not _COUNTRY.match(value):
            raise ValueError("country must be an ISO 3166-1 alpha-2 code")
        return value

    @field_validator("salary_currency")
    @classmethod
    def _currency_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.upper()
        if not _CURRENCY.match(value):
            raise ValueError("salary_currency must be an ISO 4217 code")
        return value

    @field_validator("application_url", "source_url")
    @classmethod
    def _http_url(cls, value: str | None) -> str | None:
        if not value:
            return None
        if not is_http_url(value):
            raise ValueError("must be an absolute http(s) URL")
        return value

    @field_validator("posted_at", "fetched_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("datetime must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _salary_range(self) -> CanonicalJob:
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_min > self.salary_max
        ):
            raise ValueError("salary_min must not exceed salary_max")
        return self

    @property
    def url(self) -> str:
        """Best link for the seeker; the legacy single-URL field."""
        return self.application_url or self.source_url or ""

    @property
    def location_label(self) -> str | None:
        """Display location, e.g. ``Remote - India``."""
        prefix = {WorkMode.REMOTE: "Remote", WorkMode.HYBRID: "Hybrid"}.get(self.work_mode)
        if prefix and self.location:
            return f"{prefix} - {self.location}"
        return prefix or self.location

    @property
    def fingerprint(self) -> str:
        """Deterministic identifier used when the provider gives no external id."""
        basis = self.url or "|".join(
            (self.title.lower(), self.company.lower(), (self.location_label or "").lower())
        )
        return hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]

    @property
    def identity_key(self) -> tuple[str, str, str]:
        return (self.provider, self.source, self.external_id or self.fingerprint)
