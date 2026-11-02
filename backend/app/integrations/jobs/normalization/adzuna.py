from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from backend.app.integrations.jobs.normalization.base import assemble_job, require_mapping
from backend.app.integrations.jobs.normalization.fields import (
    NO_SALARY,
    SalaryRange,
    clean_text,
    country_code,
    first_value,
    normalize_salary,
    parse_employment_type,
)
from backend.app.schemas.job import CanonicalJob

COUNTRY_CURRENCY = {
    "gb": "GBP",
    "us": "USD",
    "in": "INR",
    "ca": "CAD",
    "au": "AUD",
    "nz": "NZD",
    "sg": "SGD",
    "za": "ZAR",
    "br": "BRL",
    "mx": "MXN",
    "pl": "PLN",
    "ch": "CHF",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
    "it": "EUR",
    "es": "EUR",
    "at": "EUR",
    "be": "EUR",
}


class AdzunaNormalizer:
    """Adzuna ``/v1/api/jobs/{country}/search`` records.

    Adzuna salaries flagged ``salary_is_predicted`` are model estimates, not
    employer data, so they are discarded. The currency is implied by the
    country index being searched.
    """

    provider = "adzuna"

    def normalize(self, record: Any) -> CanonicalJob:
        item = require_mapping(record)
        company = item.get("company")
        location = item.get("location") if isinstance(item.get("location"), Mapping) else {}
        area = location.get("area")
        country = country_code(area[0]) if isinstance(area, list) and area else None
        return assemble_job(
            provider=self.provider,
            source=self.provider,
            record=item,
            external_id=first_value(item, "id", "adref"),
            title=item.get("title"),
            company=company.get("display_name") if isinstance(company, Mapping) else None,
            description=item.get("description"),
            location=location.get("display_name"),
            country=country,
            employment_type=parse_employment_type(item.get("contract_type"), item.get("contract_time")),
            salary=self._salary(item, country),
            source_url=first_value(item, "redirect_url", "url"),
            posted_at=item.get("created"),
        )

    @staticmethod
    def _salary(item: Mapping[str, Any], country: str | None) -> SalaryRange:
        if clean_text(item.get("salary_is_predicted")).lower() in {"1", "true"}:
            return NO_SALARY
        return normalize_salary(
            item.get("salary_min"), item.get("salary_max"), COUNTRY_CURRENCY.get(country or "")
        )
