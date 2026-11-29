"""Backwards-compatible re-export of phone normalization utilities.

The implementation lives in :mod:`app.core.phone` (a zero-dependency leaf module)
to prevent circular imports between ``app.models.user_models`` and ``app.services.auth``.
"""
from app.core.phone import (
    PHONE_VALIDATION_ERROR,
    normalize_phone_number,
    phone_lookup_variants,
)

__all__ = [
    "PHONE_VALIDATION_ERROR",
    "normalize_phone_number",
    "phone_lookup_variants",
]
