from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ApplicationDefaults(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    portfolio_url: str = ""
    salary_expectation: str = ""
    currency: str = "USD"
    work_authorization: str = ""
    needs_visa_sponsorship: str = ""
    notice_period_days: str = ""
    city: str = ""
    country: str = ""


class ProfileIn(BaseModel):
    resume_text: str = ""
    target_titles: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    years_experience: float = 0.0
    locations: list[str] = Field(default_factory=list)
    work_mode: Literal["on-site", "remote", "hybrid"] = "hybrid"
    country: str = "us"
    application_defaults: dict[str, Any] = Field(default_factory=dict)


class ProfileOut(ProfileIn):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    updated_at: datetime
