"""Shared Pydantic types for UTC-consistent datetime serialization."""

from datetime import datetime, timezone
from typing import Annotated
from pydantic import AfterValidator, PlainSerializer


def _normalize_to_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _serialize_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        aware = dt.replace(tzinfo=timezone.utc)
    else:
        aware = dt.astimezone(timezone.utc)
    return aware.isoformat().replace("+00:00", "Z")


UTCDatetime = Annotated[
    datetime,
    AfterValidator(_normalize_to_utc_naive),
    PlainSerializer(_serialize_utc, return_type=str),
]
