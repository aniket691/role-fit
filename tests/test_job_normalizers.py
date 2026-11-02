from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlmodel import Session, SQLModel, create_engine, select

from backend.app.ai.models import NormalizedJob
from backend.app.integrations.jobs.apify.mapper import map_apify_record
from backend.app.integrations.jobs.normalization import (
    AdzunaNormalizer,
    ApifyNormalizer,
    JobNormalizationError,
    MuseNormalizer,
    RemotiveNormalizer,
    normalize_records,
)
from backend.app.integrations.jobs.normalization.fields import (
    normalize_title,
    normalize_url,
    parse_datetime,
    parse_employment_type,
    parse_location,
    parse_salary_text,
)
from backend.app.models import Job, SearchRun, User
from backend.app.schemas.job import CanonicalJob, EmploymentType, WorkMode
from backend.app.services.job_ingest_service import storage_key, upsert_job

UTC = timezone.utc

REMOTIVE_RECORD = {
    "id": 1934871,
    "url": "https://remotive.com/remote-jobs/software-dev/senior-python-engineer-1934871",
    "title": "Senior Python Engineer - Remote",
    "company_name": "Acme &amp; Co",
    "category": "Software Development",
    "tags": ["python", "django", "Python"],
    "job_type": "full_time",
    "publication_date": "2025-06-20T10:15:00",
    "candidate_required_location": "India",
    "salary": "$120k - $150k",
    "description": "<p>Build <b>APIs</b> &amp; services</p>",
}

MUSE_RECORD = {
    "id": 11223344,
    "name": "Data Scientist",
    "contents": "<p>Model things</p>",
    "publication_date": "2025-06-18T14:02:11.482315Z",
    "locations": [{"name": "Flexible / Remote"}],
    "levels": [{"name": "Mid Level", "short_name": "mid"}],
    "refs": {"landing_page": "https://www.themuse.com/jobs/globex/data-scientist"},
    "company": {"id": 1, "short_name": "globex", "name": "Globex"},
}

ADZUNA_RECORD = {
    "id": "4801234567",
    "adref": "eyJhbGciOiJIUzI1NiJ9",
    "title": "<strong>Machine Learning</strong> Engineer",
    "company": {"display_name": "Initech Ltd"},
    "location": {"display_name": "London, UK", "area": ["UK", "London"]},
    "description": "Work on ML platforms.",
    "redirect_url": "https://www.adzuna.co.uk/jobs/land/ad/4801234567?se=abc&v=1",
    "created": "2025-06-15T08:00:00Z",
    "salary_min": 60000,
    "salary_max": 80000,
    "salary_is_predicted": "0",
    "contract_type": "permanent",
    "contract_time": "full_time",
}

APIFY_RECORD = {
    "job_title": "Backend Engineer (Hybrid)",
    "company_name": "Acme",
    "location": "Bengaluru, Karnataka, India",
    "apply_url": "https://www.linkedin.com/jobs/view/3901/apply",
    "job_url": "https://www.linkedin.com/jobs/view/3901",
    "platform": "LinkedIn",
    "id": 3901,
    "job_type": "Full-time",
    "date_posted": "2025-06-10",
    "salary_min": "1,200,000",
    "salary_max": "1,800,000",
    "salary_currency": "inr",
    "description": "<div>FastAPI, MySQL</div>",
}

ACTOR = "khadinakbar/jobs-scraper"


def apify(record: dict) -> CanonicalJob:
    return ApifyNormalizer(ACTOR).normalize(record)


# 1-4. Valid records per provider -------------------------------------------------


def test_valid_remotive_record() -> None:
    job = RemotiveNormalizer().normalize(REMOTIVE_RECORD)
    assert (job.provider, job.source, job.external_id) == ("remotive", "remotive", "1934871")
    assert job.title == "Senior Python Engineer"
    assert job.company == "Acme & Co"
    assert job.description == "Build APIs & services"
    assert job.location == "India"
    assert job.country == "in"
    assert job.work_mode is WorkMode.REMOTE
    assert job.location_label == "Remote - India"
    assert job.employment_type is EmploymentType.FULL_TIME
    assert (job.salary_min, job.salary_max, job.salary_currency) == (120_000, 150_000, "USD")
    assert job.source_url == REMOTIVE_RECORD["url"]
    assert job.application_url is None
    assert job.url == REMOTIVE_RECORD["url"]
    assert job.posted_at == datetime(2025, 6, 20, 10, 15, tzinfo=UTC)
    assert job.skills == ["python", "django"]


def test_valid_muse_record() -> None:
    job = MuseNormalizer().normalize(MUSE_RECORD)
    assert (job.provider, job.source, job.external_id) == ("muse", "muse", "11223344")
    assert job.title == "Data Scientist"
    assert job.company == "Globex"
    assert job.description == "Model things"
    assert job.location is None
    assert job.work_mode is WorkMode.REMOTE
    assert job.location_label == "Remote"
    assert job.employment_type is EmploymentType.UNKNOWN
    assert job.salary_min is job.salary_max is job.salary_currency is None
    assert job.source_url == "https://www.themuse.com/jobs/globex/data-scientist"
    assert job.posted_at is not None and job.posted_at.tzinfo is not None
    assert job.posted_at.date().isoformat() == "2025-06-18"


def test_valid_adzuna_record() -> None:
    job = AdzunaNormalizer().normalize(ADZUNA_RECORD)
    assert (job.provider, job.source, job.external_id) == ("adzuna", "adzuna", "4801234567")
    assert job.title == "Machine Learning Engineer"
    assert job.company == "Initech Ltd"
    assert job.location == "London, UK"
    assert job.country == "gb"
    assert job.work_mode is WorkMode.UNKNOWN
    assert job.employment_type is EmploymentType.FULL_TIME
    assert (job.salary_min, job.salary_max, job.salary_currency) == (60_000, 80_000, "GBP")
    assert job.source_url == ADZUNA_RECORD["redirect_url"]
    assert job.posted_at == datetime(2025, 6, 15, 8, 0, tzinfo=UTC)


def test_valid_apify_record() -> None:
    job = apify(APIFY_RECORD)
    assert (job.provider, job.source, job.external_id) == ("apify", "linkedin", "3901")
    assert job.title == "Backend Engineer"
    assert job.work_mode is WorkMode.HYBRID
    assert job.location == "Bengaluru, Karnataka, India"
    assert job.location_label == "Hybrid - Bengaluru, Karnataka, India"
    assert job.country == "in"
    assert job.employment_type is EmploymentType.FULL_TIME
    assert (job.salary_min, job.salary_max, job.salary_currency) == (1_200_000, 1_800_000, "INR")
    assert job.application_url == APIFY_RECORD["apply_url"]
    assert job.source_url == APIFY_RECORD["job_url"]
    assert job.url == APIFY_RECORD["apply_url"]
    assert job.posted_at == datetime(2025, 6, 10, tzinfo=UTC)
    assert job.description == "FastAPI, MySQL"


def test_normalized_job_alias_is_canonical() -> None:
    assert NormalizedJob is CanonicalJob


# 5-8. Missing data -----------------------------------------------------------------


def test_missing_optional_fields() -> None:
    job = MuseNormalizer().normalize({"id": 9, "name": "Product Designer"})
    assert job.title == "Product Designer"
    assert job.company == ""
    assert job.description == ""
    assert job.location is None and job.country is None and job.location_label is None
    assert job.work_mode is WorkMode.UNKNOWN
    assert job.employment_type is EmploymentType.UNKNOWN
    assert job.application_url is None and job.source_url is None and job.url == ""
    assert job.posted_at is None
    assert job.skills == []
    assert job.fetched_at.tzinfo is not None


@pytest.mark.parametrize("salary", [None, "", "Competitive", "DOE"])
def test_missing_salary_remotive(salary: str | None) -> None:
    job = RemotiveNormalizer().normalize({**REMOTIVE_RECORD, "salary": salary})
    assert job.salary_min is job.salary_max is job.salary_currency is None


def test_missing_salary_adzuna_and_predicted_salary_dropped() -> None:
    record = {k: v for k, v in ADZUNA_RECORD.items() if not k.startswith("salary")}
    assert AdzunaNormalizer().normalize(record).salary_currency is None
    predicted = AdzunaNormalizer().normalize({**ADZUNA_RECORD, "salary_is_predicted": "1"})
    assert predicted.salary_min is predicted.salary_max is predicted.salary_currency is None


def test_missing_location() -> None:
    adzuna = AdzunaNormalizer().normalize({k: v for k, v in ADZUNA_RECORD.items() if k != "location"})
    assert adzuna.location is None and adzuna.country is None and adzuna.location_label is None

    remote = apify({"title": "SRE", "id": "a1", "is_remote": True})
    assert remote.location is None
    assert remote.work_mode is WorkMode.REMOTE
    assert remote.location_label == "Remote"

    remotive = RemotiveNormalizer().normalize({**REMOTIVE_RECORD, "candidate_required_location": ""})
    assert remotive.location is None and remotive.location_label == "Remote"


def test_missing_posted_date() -> None:
    for normalizer, record, key in (
        (RemotiveNormalizer(), REMOTIVE_RECORD, "publication_date"),
        (MuseNormalizer(), MUSE_RECORD, "publication_date"),
        (AdzunaNormalizer(), ADZUNA_RECORD, "created"),
        (ApifyNormalizer(ACTOR), APIFY_RECORD, "date_posted"),
    ):
        job = normalizer.normalize({k: v for k, v in record.items() if k != key})
        assert job.posted_at is None
        assert job.fetched_at.tzinfo is not None


# 9. Work mode ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "place", "mode", "country"),
    [
        ("Remote - India", "India", WorkMode.REMOTE, "in"),
        ("India - Remote", "India", WorkMode.REMOTE, "in"),
        ("India (Remote)", "India", WorkMode.REMOTE, "in"),
        ("Remote", None, WorkMode.REMOTE, None),
        ("Worldwide", None, WorkMode.REMOTE, None),
        ("USA Only", "USA", WorkMode.UNKNOWN, "us"),
        ("Hybrid - Austin, TX", "Austin, TX", WorkMode.HYBRID, "us"),
        ("On-site: Berlin, Germany", "Berlin, Germany", WorkMode.ONSITE, "de"),
        ("New York, NY", "New York, NY", WorkMode.UNKNOWN, "us"),
        ("USA, Canada, Mexico", "USA, Canada, Mexico", WorkMode.UNKNOWN, None),
        ("Location n/a", None, WorkMode.UNKNOWN, None),
        ("", None, WorkMode.UNKNOWN, None),
    ],
)
def test_location_and_work_mode_variants(
    raw: str, place: str | None, mode: WorkMode, country: str | None
) -> None:
    parsed = parse_location(raw)
    assert (parsed.location, parsed.work_mode, parsed.country) == (place, mode, country)


@pytest.mark.parametrize(
    ("record", "mode"),
    [
        ({"workplaceType": "On-site"}, WorkMode.ONSITE),
        ({"work_mode": "HYBRID"}, WorkMode.HYBRID),
        ({"isRemote": "true"}, WorkMode.REMOTE),
        ({"is_remote": True, "location": "Hybrid - Pune"}, WorkMode.REMOTE),
        ({"title": "Data Engineer | Hybrid"}, WorkMode.HYBRID),
        ({"title": "Engineer - Remote"}, WorkMode.REMOTE),
        ({}, WorkMode.UNKNOWN),
    ],
)
def test_apify_work_mode_signals(record: dict, mode: WorkMode) -> None:
    job = apify({"title": "Engineer", "id": "x", **record})
    assert job.work_mode is mode


@pytest.mark.parametrize(
    ("raw", "title", "mode"),
    [
        ("Senior Python Engineer - Remote", "Senior Python Engineer", WorkMode.REMOTE),
        ("Backend Engineer (Hybrid)", "Backend Engineer", WorkMode.HYBRID),
        ("QA Lead, On-site", "QA Lead", WorkMode.ONSITE),
        ("Remote Sensing Analyst", "Remote Sensing Analyst", WorkMode.UNKNOWN),
        ("Engineer - Remote Sensing", "Engineer - Remote Sensing", WorkMode.UNKNOWN),
        ("Hybrid Cloud Architect", "Hybrid Cloud Architect", WorkMode.UNKNOWN),
        ("Remote", "Remote", WorkMode.UNKNOWN),
    ],
)
def test_title_suffix_stripping_is_conservative(raw: str, title: str, mode: WorkMode) -> None:
    assert normalize_title(raw) == (title, mode)


# 10. Employment type ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("full_time", EmploymentType.FULL_TIME),
        ("Full-time", EmploymentType.FULL_TIME),
        ("FULLTIME", EmploymentType.FULL_TIME),
        ("part_time", EmploymentType.PART_TIME),
        ("Part Time", EmploymentType.PART_TIME),
        ("contract", EmploymentType.CONTRACT),
        ("Freelance", EmploymentType.CONTRACT),
        ("Full-time, Contract", EmploymentType.CONTRACT),
        ("Internship", EmploymentType.INTERNSHIP),
        ("intern", EmploymentType.INTERNSHIP),
        ("Temporary", EmploymentType.TEMPORARY),
        ("seasonal", EmploymentType.TEMPORARY),
        ("permanent", EmploymentType.UNKNOWN),
        ("", EmploymentType.UNKNOWN),
        (None, EmploymentType.UNKNOWN),
    ],
)
def test_employment_type_variants(raw: str | None, expected: EmploymentType) -> None:
    assert parse_employment_type(raw) is expected


def test_provider_employment_mappings() -> None:
    adzuna = AdzunaNormalizer()
    assert adzuna.normalize({**ADZUNA_RECORD, "contract_type": "contract"}).employment_type is EmploymentType.CONTRACT
    assert (
        adzuna.normalize({**ADZUNA_RECORD, "contract_time": "part_time"}).employment_type
        is EmploymentType.PART_TIME
    )
    muse = MuseNormalizer().normalize({**MUSE_RECORD, "levels": [{"name": "Internship"}]})
    assert muse.employment_type is EmploymentType.INTERNSHIP
    remotive = RemotiveNormalizer().normalize({**REMOTIVE_RECORD, "job_type": "freelance"})
    assert remotive.employment_type is EmploymentType.CONTRACT


# 11. Salary ------------------------------------------------------------------------


def test_invalid_salary_range_is_dropped_not_rejected() -> None:
    adzuna = AdzunaNormalizer().normalize({**ADZUNA_RECORD, "salary_min": 90000, "salary_max": 50000})
    assert adzuna.title == "Machine Learning Engineer"
    assert adzuna.salary_min is adzuna.salary_max is adzuna.salary_currency is None

    negative = apify({**APIFY_RECORD, "salary_min": -5, "salary_max": 0})
    assert negative.salary_min is negative.salary_max is None


def test_canonical_model_rejects_inverted_salary() -> None:
    with pytest.raises(ValidationError):
        CanonicalJob(provider="adzuna", source="adzuna", title="X", salary_min=10, salary_max=5)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$120k - $150k", (120_000, 150_000, "USD")),
        ("€60,000–€75,000", (60_000, 75_000, "EUR")),
        ("INR 12,00,000 - 18,00,000", (1_200_000, 1_800_000, "INR")),
        ("up to £80k", (None, 80_000, "GBP")),
        ("From 100000 USD", (100_000, None, "USD")),
        ("90000", (90_000, 90_000, None)),
        ("$50/hr", (None, None, None)),
        ("$8,000 per month", (None, None, None)),
        ("$150k - $120k", (None, None, None)),
    ],
)
def test_salary_text_parsing(text: str, expected: tuple) -> None:
    assert parse_salary_text(text) == expected


def test_apify_non_annual_salary_interval_dropped() -> None:
    job = apify({**APIFY_RECORD, "salary_interval": "hourly", "salary_min": 40, "salary_max": 60})
    assert job.salary_min is job.salary_max is job.salary_currency is None


# 12. Malformed data ----------------------------------------------------------------


@pytest.mark.parametrize("record", [None, "text", 42, ["list"]])
def test_non_object_record_rejected(record: object) -> None:
    with pytest.raises(JobNormalizationError):
        RemotiveNormalizer().normalize(record)


@pytest.mark.parametrize("title", [None, "", "   ", "---", "<p></p>"])
def test_missing_or_blank_title_rejected(title: str | None) -> None:
    with pytest.raises(JobNormalizationError):
        AdzunaNormalizer().normalize({**ADZUNA_RECORD, "title": title})


def test_malformed_fields_become_null() -> None:
    job = apify(
        {
            "title": "Engineer",
            "id": "m1",
            "company_name": ["not", "text"],
            "apply_url": "javascript:alert(1)",
            "job_url": "not a url",
            "date_posted": "yesterday",
            "salary_min": "n/a",
            "salary_currency": "dollars",
            "country": "Narnia",
        }
    )
    assert job.company == ""
    assert job.application_url is None and job.source_url is None
    assert job.posted_at is None
    assert job.salary_min is None and job.salary_currency is None
    assert job.country is None


def test_normalize_records_skips_bad_records() -> None:
    records = [None, "junk", {}, {"id": 1, "title": ""}, REMOTIVE_RECORD]
    jobs = normalize_records(RemotiveNormalizer(), records)
    assert [job.external_id for job in jobs] == ["1934871"]
    assert normalize_records(RemotiveNormalizer(), None) == []


def test_apify_mapper_returns_none_for_invalid_or_blocked() -> None:
    assert map_apify_record({"url": "https://indeed.com/viewjob?jk=1"}, actor=ACTOR) is None
    assert map_apify_record({**APIFY_RECORD, "platform": "Glassdoor"}, actor=ACTOR) is None
    assert (
        map_apify_record(
            {"title": "X", "id": "1", "apply_url": "https://www.glassdoor.com/job/1"}, actor=ACTOR
        )
        is None
    )


def test_datetime_parsing_rules() -> None:
    now = datetime(2025, 7, 1, tzinfo=UTC)
    assert parse_datetime("2025-06-01T12:00:00+05:30", now=now) == datetime(2025, 6, 1, 6, 30, tzinfo=UTC)
    assert parse_datetime("2025-06-01T12:00:00", now=now) == datetime(2025, 6, 1, 12, tzinfo=UTC)
    assert parse_datetime(1748779200, now=now) == datetime(2025, 6, 1, 12, tzinfo=UTC)
    assert parse_datetime(1748779200000, now=now) == datetime(2025, 6, 1, 12, tzinfo=UTC)
    assert parse_datetime("Sun, 01 Jun 2025 12:00:00 GMT", now=now) == datetime(2025, 6, 1, 12, tzinfo=UTC)
    assert parse_datetime(now + timedelta(days=30), now=now) is None
    assert parse_datetime("1970-01-01", now=now) is None
    assert parse_datetime("3 days ago", now=now) is None
    assert parse_datetime(True, now=now) is None


def test_canonical_model_requires_aware_datetimes() -> None:
    with pytest.raises(ValidationError):
        CanonicalJob(provider="muse", source="muse", title="X", posted_at=datetime(2025, 1, 1))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  https://example.com/jobs/1?utm_source=x#apply  ", "https://example.com/jobs/1?utm_source=x#apply"),
        ("//example.com/job", "https://example.com/job"),
        ("www.example.com/job", "https://www.example.com/job"),
        ("ftp://example.com/job", None),
        ("mailto:jobs@example.com", None),
        ("https://exa mple.com", None),
        (None, None),
    ],
)
def test_url_cleanup_is_safe(raw: str | None, expected: str | None) -> None:
    assert normalize_url(raw) == expected


# 13. Provenance --------------------------------------------------------------------


def test_source_and_external_id_preserved() -> None:
    remotive = RemotiveNormalizer().normalize(REMOTIVE_RECORD)
    adzuna = AdzunaNormalizer().normalize({**ADZUNA_RECORD, "id": 4801234567.0})
    linkedin = apify(APIFY_RECORD)
    indeed = apify({"title": "Analyst", "jobKey": "abc123", "url": "https://www.indeed.com/viewjob?jk=abc123"})

    assert remotive.external_id == "1934871"
    assert adzuna.external_id == "4801234567"
    assert (linkedin.provider, linkedin.source, linkedin.external_id) == ("apify", "linkedin", "3901")
    assert (indeed.provider, indeed.source, indeed.external_id) == ("apify", "indeed", "abc123")

    assert remotive.raw_metadata == REMOTIVE_RECORD
    assert remotive.raw_metadata is not REMOTIVE_RECORD
    assert linkedin.raw_metadata["platform"] == "LinkedIn"


def test_adzuna_falls_back_to_adref() -> None:
    record = {k: v for k, v in ADZUNA_RECORD.items() if k != "id"}
    assert AdzunaNormalizer().normalize(record).external_id == "eyJhbGciOiJIUzI1NiJ9"


def test_apify_source_falls_back_to_actor_name() -> None:
    job = ApifyNormalizer("someone/custom-board-scraper").normalize({"title": "Analyst", "id": "7"})
    assert job.source == "custom-board-scraper"


def test_missing_external_id_uses_stable_fingerprint() -> None:
    record = {"title": "Analyst", "company": "Globex", "url": "https://www.indeed.com/viewjob?jk=zz"}
    first, second = apify(record), apify(dict(record))
    assert first.external_id is None
    assert first.fingerprint == second.fingerprint
    assert len(first.fingerprint) == 16
    assert first.identity_key == ("apify", "indeed", first.fingerprint)


def test_storage_key_keeps_legacy_row_shape() -> None:
    assert storage_key(RemotiveNormalizer().normalize(REMOTIVE_RECORD)) == ("remotive", "1934871")
    assert storage_key(MuseNormalizer().normalize(MUSE_RECORD)) == ("muse", "11223344")
    assert storage_key(AdzunaNormalizer().normalize(ADZUNA_RECORD)) == ("adzuna", "4801234567")
    assert storage_key(apify(APIFY_RECORD)) == ("apify", "linkedin:3901")


def test_upsert_job_writes_legacy_columns_and_is_idempotent() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine, tables=[User.__table__, SearchRun.__table__, Job.__table__])
    user_id = "u-1"
    job = apify(APIFY_RECORD)
    with Session(engine) as session:
        first = upsert_job(session, user_id=user_id, search_run_id=None, job=job)
        session.commit()
        renamed = job.model_copy(update={"title": "Staff Backend Engineer"})
        second = upsert_job(session, user_id=user_id, search_run_id=None, job=renamed)
        session.commit()
        rows = session.exec(select(Job)).all()

    assert first.id == second.id
    assert len(rows) == 1
    row = rows[0]
    assert (row.source, row.external_id) == ("apify", "linkedin:3901")
    assert row.title == "Staff Backend Engineer"
    assert row.location == "Hybrid - Bengaluru, Karnataka, India"
    assert row.url == APIFY_RECORD["apply_url"]
    assert row.raw == APIFY_RECORD
