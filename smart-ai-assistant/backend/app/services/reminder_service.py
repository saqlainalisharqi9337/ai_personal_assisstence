"""Reminder business logic enforcing strict user ownership."""

from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.reminder import Reminder
from app.utils.time_utils import ensure_utc_naive, utcnow_naive

VALID_REMINDER_STATUSES = {"pending", "delivered", "dismissed", "completed"}
VALID_RECURRENCE_RULES = {"none", "daily", "weekly", "custom"}


def list_reminders(
    db: Session,
    user_id: int,
    status_filter: Optional[str] = None,
) -> list[Reminder]:
    """List reminders belonging to user_id."""
    query = db.query(Reminder).filter(Reminder.user_id == user_id)
    if status_filter and status_filter != "all":
        if status_filter not in VALID_REMINDER_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid reminder status: {status_filter}",
            )
        query = query.filter(Reminder.status == status_filter)
    return query.order_by(Reminder.remind_at.asc()).all()


def get_reminder_for_user(db: Session, user_id: int, reminder_id: int) -> Reminder:
    """Fetch a reminder owned by user_id or raise 404."""
    reminder = (
        db.query(Reminder)
        .filter(Reminder.id == reminder_id, Reminder.user_id == user_id)
        .first()
    )
    if not reminder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reminder #{reminder_id} not found.",
        )
    return reminder


def create_reminder(
    db: Session,
    user_id: int,
    title: str,
    remind_at: datetime,
    recurrence_rule: str = "none",
    recurrence_interval_days: int = 1,
    timezone_name: str = "UTC",
) -> Reminder:
    """Create a new scheduled reminder."""
    if recurrence_rule not in VALID_RECURRENCE_RULES:
        raise HTTPException(status_code=400, detail="Invalid reminder recurrence rule.")
    if not 1 <= recurrence_interval_days <= 365:
        raise HTTPException(status_code=400, detail="Recurrence interval must be between 1 and 365 days.")
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(status_code=400, detail="Invalid IANA timezone name.") from exc
    normalized_time = ensure_utc_naive(remind_at)
    reminder = Reminder(
        user_id=user_id,
        title=title.strip(),
        remind_at=normalized_time,
        recurrence_rule=recurrence_rule,
        recurrence_interval_days=recurrence_interval_days,
        timezone_name=timezone_name,
        recurrence_anchor_at=normalized_time if recurrence_rule != "none" else None,
        status="pending",
        notified_at=None,
        acknowledged=False,
        created_at=utcnow_naive(),
    )
    db.add(reminder)
    db.commit()
    db.refresh(reminder)
    return reminder


def update_reminder(
    db: Session,
    user_id: int,
    reminder_id: int,
    title: Optional[str] = None,
    remind_at: Optional[datetime] = None,
    status_val: Optional[str] = None,
    recurrence_rule: Optional[str] = None,
    recurrence_interval_days: Optional[int] = None,
    timezone_name: Optional[str] = None,
) -> Reminder:
    """Update a reminder owned by user_id."""
    reminder = get_reminder_for_user(db, user_id, reminder_id)

    if title is not None:
        reminder.title = title.strip()

    recurrence_changed = recurrence_rule is not None or remind_at is not None
    if recurrence_rule is not None:
        if recurrence_rule not in VALID_RECURRENCE_RULES:
            raise HTTPException(status_code=400, detail="Invalid reminder recurrence rule.")
        reminder.recurrence_rule = recurrence_rule
    if recurrence_interval_days is not None:
        if not 1 <= recurrence_interval_days <= 365:
            raise HTTPException(status_code=400, detail="Recurrence interval must be between 1 and 365 days.")
        reminder.recurrence_interval_days = recurrence_interval_days
    if timezone_name is not None:
        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise HTTPException(status_code=400, detail="Invalid IANA timezone name.") from exc
        reminder.timezone_name = timezone_name

    if remind_at is not None:
        normalized_time = ensure_utc_naive(remind_at)
        reminder.remind_at = normalized_time
        # If rescheduled into the future and no explicit status was passed, reset to pending
        if status_val is None and normalized_time > utcnow_naive():
            reminder.status = "pending"
            reminder.notified_at = None
            reminder.acknowledged = False

    if status_val is not None:
        if status_val not in VALID_REMINDER_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Status must be one of: pending, delivered, dismissed.",
            )
        reminder.status = status_val
        if status_val == "delivered" and reminder.notified_at is None:
            reminder.notified_at = utcnow_naive()
        elif status_val == "pending":
            reminder.notified_at = None
            reminder.acknowledged = False

    if recurrence_changed:
        reminder.recurrence_anchor_at = (
            reminder.remind_at if reminder.recurrence_rule != "none" else None
        )

    db.commit()
    db.refresh(reminder)
    return reminder


def mark_delivered(db: Session, user_id: int, reminder_id: int) -> Reminder:
    """Manually mark a reminder as delivered."""
    reminder = get_reminder_for_user(db, user_id, reminder_id)
    reminder.status = "delivered"
    if reminder.notified_at is None:
        reminder.notified_at = utcnow_naive()
    reminder.acknowledged = True
    db.commit()
    db.refresh(reminder)
    return reminder


def snooze_reminder(db: Session, user_id: int, reminder_id: int, minutes: int) -> Reminder:
    """Reschedule a reminder without changing its recurrence anchor."""
    if minutes not in {5, 10, 15, 30, 60}:
        raise HTTPException(status_code=400, detail="Snooze must be 5, 10, 15, 30, or 60 minutes.")
    reminder = get_reminder_for_user(db, user_id, reminder_id)
    reminder.remind_at = utcnow_naive() + timedelta(minutes=minutes)
    reminder.status = "pending"
    reminder.notified_at = None
    reminder.acknowledged = False
    db.commit()
    db.refresh(reminder)
    return reminder


def complete_reminder(db: Session, user_id: int, reminder_id: int) -> Reminder:
    """Mark a reminder completed while preserving its historical record."""
    reminder = get_reminder_for_user(db, user_id, reminder_id)
    reminder.status = "completed"
    reminder.acknowledged = True
    db.commit()
    db.refresh(reminder)
    return reminder


def acknowledge_alert(db: Session, user_id: int, reminder_id: int) -> Reminder:
    """Mark a delivered reminder alert as acknowledged by the UI."""
    reminder = get_reminder_for_user(db, user_id, reminder_id)
    reminder.acknowledged = True
    db.commit()
    db.refresh(reminder)
    return reminder


def get_unacknowledged_alerts(db: Session, user_id: int) -> list[Reminder]:
    """Return delivered reminders that have not yet been acknowledged by the user."""
    return (
        db.query(Reminder)
        .filter(
            Reminder.user_id == user_id,
            Reminder.status == "delivered",
            Reminder.acknowledged.is_(False),
        )
        .order_by(Reminder.notified_at.asc())
        .all()
    )


def delete_reminder(db: Session, user_id: int, reminder_id: int) -> dict:
    """Delete a user-owned reminder."""
    reminder = get_reminder_for_user(db, user_id, reminder_id)
    title = reminder.title
    db.delete(reminder)
    db.commit()
    return {"id": reminder_id, "title": title, "deleted": True}
