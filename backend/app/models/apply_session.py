from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import Column, DateTime, JSON, Text
from sqlmodel import Field, SQLModel

from backend.app.models.base import new_id, utcnow


class ApplySession(SQLModel, table=True):
    __tablename__ = "apply_sessions"

    id: str = Field(default_factory=new_id, primary_key=True, max_length=36)
    user_id: str = Field(foreign_key="users.id", index=True, max_length=36)
    job_id: str = Field(foreign_key="jobs.id", index=True, max_length=36)
    application_id: Optional[str] = Field(default=None, foreign_key="applications.id", max_length=36)
    status: str = Field(default="awaiting_confirmation", max_length=32, index=True)
    proposed_answers: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    confirmed_answers: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    fields_needing_confirmation: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    fill_token_hash: str = Field(default="", max_length=128)
    fill_token_used: bool = Field(default=False)
    fill_report: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    expires_at: Optional[datetime] = Field(default=None, sa_column=Column(DateTime, nullable=True))
    created_at: datetime = Field(default_factory=utcnow, sa_column=Column(DateTime, nullable=False))
    updated_at: datetime = Field(default_factory=utcnow, sa_column=Column(DateTime, nullable=False))
