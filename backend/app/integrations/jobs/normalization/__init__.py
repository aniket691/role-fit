"""Provider record -> CanonicalJob normalization.

Providers fetch raw records; a normalizer per provider maps them onto
``CanonicalJob``. Nothing downstream parses provider-specific payloads.
"""

from backend.app.integrations.jobs.normalization.adzuna import AdzunaNormalizer
from backend.app.integrations.jobs.normalization.apify import ApifyNormalizer
from backend.app.integrations.jobs.normalization.base import (
    JobNormalizationError,
    JobNormalizer,
    normalize_records,
)
from backend.app.integrations.jobs.normalization.remotive import RemotiveNormalizer
from backend.app.integrations.jobs.normalization.themuse import MuseNormalizer

__all__ = [
    "AdzunaNormalizer",
    "ApifyNormalizer",
    "JobNormalizationError",
    "JobNormalizer",
    "MuseNormalizer",
    "RemotiveNormalizer",
    "normalize_records",
]
