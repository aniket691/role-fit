from __future__ import annotations

from backend.app.services.apply_session_service import (
    FIELD_LABELS,
    IMPORTANT_FIELDS,
    _fields_needing_confirmation,
    _hash_token,
    _propose_answers,
)


class _User:
    name = "Ada Lovelace"
    email = "ada@example.com"


class _Profile:
    resume_text = "Built analytical engines."
    locations = ["London"]
    country = "gb"
    application_defaults = {
        "phone": "+44 7700 900123",
        "salary_expectation": "120000",
        "currency": "GBP",
        "work_authorization": "Authorized to work in UK",
        "needs_visa_sponsorship": "no",
        "notice_period_days": "30",
    }


def test_propose_answers_prefers_defaults_and_user() -> None:
    answers = _propose_answers(_User(), _Profile(), None)
    assert answers["full_name"] == "Ada Lovelace"
    assert answers["email"] == "ada@example.com"
    assert answers["phone"] == "+44 7700 900123"
    assert answers["city"] == "London"
    assert answers["country"] == "gb"
    assert answers["resume_text"].startswith("Built")


def test_important_fields_always_need_confirmation() -> None:
    answers = _propose_answers(_User(), _Profile(), None)
    needing = _fields_needing_confirmation(answers)
    for key in IMPORTANT_FIELDS:
        assert key in needing
    assert "full_name" in FIELD_LABELS
    assert _hash_token("abc") != _hash_token("abd")
