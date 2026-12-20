"""UTC time helpers avoiding deprecated datetime.utcnow()."""

from datetime import datetime, timezone


def utcnow_naive() -> datetime:
    """Return current UTC datetime without tzinfo for consistent SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def ensure_utc_naive(dt: datetime) -> datetime:
    """Normalize an aware or naive datetime to UTC naive."""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)
