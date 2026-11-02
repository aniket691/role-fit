from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ApplyConfirmIn(BaseModel):
    answers: dict[str, Any] = Field(default_factory=dict)
    save_as_defaults: bool = True


class ApplyFilledIn(BaseModel):
    filled_fields: list[str] = Field(default_factory=list)
    skipped_fields: list[str] = Field(default_factory=list)
    unmapped_fields: list[str] = Field(default_factory=list)
    notes: str = ""
    token: str | None = None
    session_id: str | None = None
