"""Provider-independent field normalizers. Every helper returns ``None`` or
``UNKNOWN`` instead of guessing when the input is missing or unparseable."""

from __future__ import annotations

import html
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from backend.app.schemas.job import (
    EXTERNAL_ID_MAX,
    SLUG_MAX,
    EmploymentType,
    WorkMode,
    is_http_url,
)

_WS = re.compile(r"\s+")
_TAG = re.compile(r"<[^>]+>")


def clean_text(value: Any) -> str:
    if value is None or isinstance(value, (bool, dict, list)):
        return ""
    return _WS.sub(" ", html.unescape(str(value))).strip()


def plain_text(value: Any) -> str:
    if not isinstance(value, str):
        return clean_text(value)
    return clean_text(_TAG.sub(" ", value))


def clip(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    return value[:limit].rstrip()


def first_value(record: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        value = record.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        return value
    return None


def first_text(record: Mapping[str, Any], *keys: str) -> str:
    """First non-empty text among ``keys``; nested ``{"name": ...}`` objects are unwrapped."""
    for key in keys:
        value = record.get(key)
        if isinstance(value, Mapping):
            value = first_value(value, "name", "display_name", "displayName", "title", "url")
        text = clean_text(value)
        if text:
            return text
    return ""


def slug(value: Any) -> str:
    text = re.sub(r"[^a-z0-9_.-]+", "-", clean_text(value).lower()).strip("-._")
    return text[:SLUG_MAX]


def normalize_external_id(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value.is_integer():
            value = int(value)
    text = clean_text(value)
    return text[:EXTERNAL_ID_MAX] or None


_TITLE_MODE_SUFFIX = re.compile(
    r"\s*(?:[-–—|/:,]\s*|\(\s*|\[\s*)"
    r"(?P<mode>(?:100%\s*|fully\s+)?remote|hybrid|on[\s-]?site|in[\s-]office)"
    r"\s*[)\]]?\s*$",
    re.IGNORECASE,
)


def normalize_title(value: Any) -> tuple[str, WorkMode]:
    """Strip a trailing work-mode marker such as ``- Remote`` or ``(Hybrid)``.

    The marker is removed only when it is set off by a separator, so titles
    like ``Remote Sensing Engineer`` are left untouched.
    """
    title = plain_text(value)
    match = _TITLE_MODE_SUFFIX.search(title)
    if not match or match.start() == 0:
        return title, WorkMode.UNKNOWN
    stripped = title[: match.start()].rstrip(" -–—|/:,")
    if not any(ch.isalnum() for ch in stripped):
        return title, WorkMode.UNKNOWN
    return stripped, parse_work_mode(match.group("mode"))


def normalize_company(value: Any) -> str:
    return plain_text(value).strip(" ,;|")


_HYBRID = re.compile(r"\bhybrid\b")
_REMOTE = re.compile(
    r"\b(remote|work from home|wfh|anywhere|worldwide|distributed|telecommute|telework)\b"
)
_ONSITE = re.compile(r"\b(on ?site|in office|office based|onsite)\b")


def parse_work_mode(*values: Any) -> WorkMode:
    """First recognizable work mode among ``values``; hybrid wins over remote in one value."""
    for value in values:
        if isinstance(value, WorkMode):
            if value is not WorkMode.UNKNOWN:
                return value
            continue
        text = clean_text(value).lower().replace("_", " ").replace("-", " ")
        if not text:
            continue
        if _HYBRID.search(text):
            return WorkMode.HYBRID
        if _REMOTE.search(text):
            return WorkMode.REMOTE
        if _ONSITE.search(text):
            return WorkMode.ONSITE
    return WorkMode.UNKNOWN


_EMPLOYMENT_PATTERNS: tuple[tuple[EmploymentType, re.Pattern[str]], ...] = (
    (EmploymentType.INTERNSHIP, re.compile(r"\b(intern|internship|trainee ?ship)\b")),
    (EmploymentType.CONTRACT, re.compile(r"\b(contract|contractor|freelance|freelancer|c2c|1099)\b")),
    (EmploymentType.TEMPORARY, re.compile(r"\b(temporary|temp|seasonal|fixed term)\b")),
    (EmploymentType.PART_TIME, re.compile(r"\bpart ?time\b")),
    (EmploymentType.FULL_TIME, re.compile(r"\bfull ?time\b")),
)


def parse_employment_type(*values: Any) -> EmploymentType:
    """First recognizable employment type among ``values``, checked in order."""
    for value in values:
        items = value if isinstance(value, (list, tuple)) else [value]
        for item in items:
            text = clean_text(item).lower().replace("_", " ").replace("-", " ")
            if not text:
                continue
            for employment_type, pattern in _EMPLOYMENT_PATTERNS:
                if pattern.search(text):
                    return employment_type
    return EmploymentType.UNKNOWN


COUNTRY_NAMES: dict[str, str] = {
    "india": "in",
    "united states": "us",
    "united states of america": "us",
    "usa": "us",
    "us": "us",
    "u.s.": "us",
    "u.s.a.": "us",
    "united kingdom": "gb",
    "uk": "gb",
    "u.k.": "gb",
    "great britain": "gb",
    "england": "gb",
    "scotland": "gb",
    "canada": "ca",
    "australia": "au",
    "germany": "de",
    "deutschland": "de",
    "france": "fr",
    "netherlands": "nl",
    "nederland": "nl",
    "ireland": "ie",
    "singapore": "sg",
    "new zealand": "nz",
    "spain": "es",
    "italy": "it",
    "poland": "pl",
    "brazil": "br",
    "mexico": "mx",
    "south africa": "za",
    "switzerland": "ch",
    "austria": "at",
    "belgium": "be",
}

US_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE "
    "NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)

_PLACEHOLDER_LOCATIONS = frozenset(
    {"", "n/a", "na", "none", "null", "location n/a", "unknown", "not specified", "-", "tbd"}
)
_LOCATION_NOISE = re.compile(
    r"\b(?:100%\s*|fully\s+)?(?:remote(?:\s+first)?|work\s+from\s+home|wfh|anywhere|worldwide|"
    r"hybrid|on[\s-]?site|in[\s-]office|flexible|only|based)\b",
    re.IGNORECASE,
)
_EDGE_SEPARATORS = " -–—|/,;:()[]"


def country_code(value: Any) -> str | None:
    """ISO alpha-2 code for an explicit country field (name or code)."""
    text = clean_text(value).lower()
    if not text:
        return None
    if text in COUNTRY_NAMES:
        return COUNTRY_NAMES[text]
    if text == "gb" or (len(text) == 2 and text.isalpha()):
        return text
    return None


def _country_from_place(place: str) -> str | None:
    """Country of a single place; ``None`` for multi-country regions."""
    parts = [part.strip().lower() for part in re.split(r"[,|/;]|\s[-–—]\s", place) if part.strip()]
    countries = {COUNTRY_NAMES[part] for part in parts if part in COUNTRY_NAMES}
    if len(countries) == 1:
        return countries.pop()
    if not countries and len(parts) > 1 and parts[-1].upper() in US_STATES:
        return "us"
    return None


@dataclass(frozen=True)
class ParsedLocation:
    location: str | None = None
    country: str | None = None
    work_mode: WorkMode = WorkMode.UNKNOWN


def parse_location(value: Any) -> ParsedLocation:
    """Split ``Remote - India`` / ``India (Remote)`` / ``Remote`` into place, country and mode."""
    text = clean_text(value)
    if text.lower() in _PLACEHOLDER_LOCATIONS:
        return ParsedLocation()
    mode = parse_work_mode(text)
    place = _LOCATION_NOISE.sub(" ", text)
    place = re.sub(r"[()\[\]]", " ", place)
    place = re.sub(r"\s*([,;|/])\s*(?:[,;|/]\s*)*", r"\1 ", place)
    place = _WS.sub(" ", place).strip(_EDGE_SEPARATORS)
    place = re.sub(r"\s+[-–—]\s*$|^\s*[-–—]\s+", "", place).strip(_EDGE_SEPARATORS)
    if not any(ch.isalnum() for ch in place):
        place = ""
    return ParsedLocation(location=place or None, country=_country_from_place(place), work_mode=mode)


_CURRENCY_CODES = re.compile(
    r"\b(USD|EUR|GBP|INR|CAD|AUD|SGD|CHF|JPY|NZD|SEK|NOK|DKK|PLN|BRL|MXN|ZAR|AED)\b", re.IGNORECASE
)
_CURRENCY_SYMBOLS: tuple[tuple[str, str], ...] = (
    ("US$", "USD"),
    ("CA$", "CAD"),
    ("C$", "CAD"),
    ("AU$", "AUD"),
    ("A$", "AUD"),
    ("€", "EUR"),
    ("£", "GBP"),
    ("₹", "INR"),
    ("$", "USD"),
)
_NON_ANNUAL = re.compile(
    r"(/\s*(hr|hour|h|day|week|wk|month|mo)\b|\bper\s+(hour|day|week|month)\b|"
    r"\b(hourly|daily|weekly|monthly)\b|\ban?\s+hour\b)"
)
_AMOUNT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*([km])?(?![a-z])")


def normalize_currency(value: Any) -> str | None:
    text = clean_text(value)
    if not text:
        return None
    for symbol, code in _CURRENCY_SYMBOLS:
        if text == symbol:
            return code
    text = text.upper()
    return text if re.fullmatch(r"[A-Z]{3}", text) else None


def to_amount(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        amount = float(value)
    else:
        match = _AMOUNT.search(clean_text(value).lower())
        if not match:
            return None
        amount = float(match.group(1).replace(",", ""))
        amount *= {"k": 1_000, "m": 1_000_000}.get(match.group(2) or "", 1)
    if not math.isfinite(amount) or amount <= 0:
        return None
    return amount


SalaryRange = tuple[float | None, float | None, str | None]
NO_SALARY: SalaryRange = (None, None, None)


def normalize_salary(minimum: Any, maximum: Any, currency: Any = None) -> SalaryRange:
    """Structured salary fields; an inverted range is dropped rather than repaired."""
    low, high = to_amount(minimum), to_amount(maximum)
    if low is None and high is None:
        return NO_SALARY
    if low is not None and high is not None and low > high:
        return NO_SALARY
    return low, high, normalize_currency(currency)


def parse_salary_text(value: Any) -> SalaryRange:
    """Parse free text such as ``$120k - $150k`` or ``up to €80,000``.

    Hourly, daily, weekly and monthly figures are ignored rather than annualised.
    """
    text = clean_text(value)
    if not text:
        return NO_SALARY
    lowered = text.lower()
    if _NON_ANNUAL.search(lowered):
        return NO_SALARY
    currency = None
    code = _CURRENCY_CODES.search(text)
    if code:
        currency = code.group(1).upper()
    else:
        currency = next((iso for symbol, iso in _CURRENCY_SYMBOLS if symbol in text), None)
    amounts = [
        amount
        for number, suffix in _AMOUNT.findall(lowered)
        if (amount := to_amount(f"{number}{suffix}")) is not None
    ]
    if not amounts:
        return NO_SALARY
    if len(amounts) >= 2:
        return normalize_salary(amounts[0], amounts[1], currency)
    amount = amounts[0]
    if re.search(r"\b(up to|max|maximum)\b", lowered):
        return normalize_salary(None, amount, currency)
    if re.search(r"\b(from|min|minimum|starting)\b", lowered) or "+" in text:
        return normalize_salary(amount, None, currency)
    return normalize_salary(amount, amount, currency)


_MAX_FUTURE_SKEW = timedelta(days=1)
_EARLIEST = datetime(1990, 1, 1, tzinfo=timezone.utc)


def parse_datetime(value: Any, *, now: datetime | None = None) -> datetime | None:
    """Timezone-aware UTC datetime, or ``None``.

    Naive timestamps are treated as UTC. Values far in the future or before
    1990 are discarded as malformed.
    """
    if value is None or isinstance(value, bool):
        return None
    parsed: datetime | None = None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)):
        parsed = _from_epoch(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if re.fullmatch(r"\d{9,13}(\.\d+)?", text):
            parsed = _from_epoch(float(text))
        else:
            parsed = _from_iso(text) or _from_rfc2822(text)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    parsed = parsed.astimezone(timezone.utc)
    now = now or datetime.now(timezone.utc)
    if parsed > now + _MAX_FUTURE_SKEW or parsed < _EARLIEST:
        return None
    return parsed


def _from_epoch(value: float) -> datetime | None:
    if not math.isfinite(value):
        return None
    seconds = value / 1000 if value > 1e11 else value
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _from_iso(text: str) -> datetime | None:
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        return datetime.fromisoformat(candidate)
    except ValueError:
        return None


def _from_rfc2822(text: str) -> datetime | None:
    try:
        return parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None


def normalize_url(value: Any) -> str | None:
    """Trim and add a scheme to protocol-relative links; never rewrites path or query."""
    if not isinstance(value, str):
        return None
    url = value.strip()
    if url.startswith("//"):
        url = f"https:{url}"
    elif url.lower().startswith("www."):
        url = f"https://{url}"
    return url if is_http_url(url) else None


def normalize_skills(value: Any, *, limit: int = 50) -> list[str]:
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple)):
        return []
    skills: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = clean_text(item.get("name") if isinstance(item, Mapping) else item)[:80]
        if text and text.lower() not in seen:
            seen.add(text.lower())
            skills.append(text)
        if len(skills) >= limit:
            break
    return skills
