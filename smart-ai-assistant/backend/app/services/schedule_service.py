"""Calendar and daily schedule helpers."""

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException
from sqlalchemy import case
from sqlalchemy.orm import Session

from app.models.reminder import Reminder
from app.models.task import Task
from app.utils.time_utils import utcnow_naive


def _utc_day_bounds(
    target_date: date,
    tz_offset_minutes: int = 0,
    timezone_name: Optional[str] = None,
) -> tuple[datetime, datetime]:
    """
    Compute UTC naive [start, end) bounds corresponding to the user's local calendar day.
    JS `new Date().getTimezoneOffset()` returns (UTC - local) in minutes, e.g. -300 for UTC+5.
    """
    local_start = datetime.combine(target_date, time.min)
    local_end = local_start + timedelta(days=1)
    if timezone_name:
        try:
            user_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise HTTPException(status_code=400, detail="Invalid IANA timezone name.") from exc
        utc_start = (
            local_start.replace(tzinfo=user_timezone)
            .astimezone(timezone.utc)
            .replace(tzinfo=None)
        )
        utc_end = (
            local_end.replace(tzinfo=user_timezone)
            .astimezone(timezone.utc)
            .replace(tzinfo=None)
        )
        return utc_start, utc_end
    utc_start = local_start + timedelta(minutes=tz_offset_minutes)
    utc_end = local_end + timedelta(minutes=tz_offset_minutes)
    return utc_start, utc_end


def get_daily_schedule(
    db: Session,
    user_id: int,
    target_date: Optional[date] = None,
    tz_offset_minutes: int = 0,
    timezone_name: Optional[str] = None,
) -> dict:
    """Return tasks due on target_date, overdue tasks (when viewing today/future), and reminders."""
    if target_date is None:
        if timezone_name:
            try:
                now_local = datetime.now(ZoneInfo(timezone_name))
            except ZoneInfoNotFoundError as exc:
                raise HTTPException(status_code=400, detail="Invalid IANA timezone name.") from exc
        else:
            now_local = utcnow_naive() - timedelta(minutes=tz_offset_minutes)
        target_date = now_local.date()

    utc_start, utc_end = _utc_day_bounds(target_date, tz_offset_minutes, timezone_name)

    day_tasks = (
        db.query(Task)
        .filter(
            Task.user_id == user_id,
            Task.due_date.is_not(None),
            Task.due_date >= utc_start,
            Task.due_date < utc_end,
        )
        .order_by(
            case((Task.priority == "high", 0), (Task.priority == "medium", 1), else_=2),
            Task.due_date.asc(),
        )
        .all()
    )

    if timezone_name:
        today_local = datetime.now(ZoneInfo(timezone_name))
    else:
        today_local = utcnow_naive() - timedelta(minutes=tz_offset_minutes)
    overdue_cutoff = (
        utcnow_naive()
        if target_date >= today_local.date()
        else utc_start
    )
    overdue_tasks = (
        db.query(Task)
        .filter(
            Task.user_id == user_id,
            Task.status != "completed",
            Task.due_date.is_not(None),
            Task.due_date < overdue_cutoff,
        )
        .order_by(
            case((Task.priority == "high", 0), (Task.priority == "medium", 1), else_=2),
            Task.due_date.asc(),
        )
        .all()
    )

    unscheduled_high_priority = (
        db.query(Task)
        .filter(
            Task.user_id == user_id,
            Task.status != "completed",
            Task.due_date.is_(None),
        )
        .order_by(Task.created_at.desc())
        .limit(10)
        .all()
    )

    day_reminders = (
        db.query(Reminder)
        .filter(
            Reminder.user_id == user_id,
            Reminder.remind_at >= utc_start,
            Reminder.remind_at < utc_end,
        )
        .order_by(Reminder.remind_at.asc())
        .all()
    )

    upcoming_end = _utc_day_bounds(
        target_date + timedelta(days=8),
        tz_offset_minutes,
        timezone_name,
    )[0]
    upcoming_tasks = (
        db.query(Task)
        .filter(
            Task.user_id == user_id,
            Task.status != "completed",
            Task.due_date.is_not(None),
            Task.due_date >= utc_end,
            Task.due_date < upcoming_end,
        )
        .order_by(
            case((Task.priority == "high", 0), (Task.priority == "medium", 1), else_=2),
            Task.due_date.asc(),
        )
        .all()
    )

    return {
        "date": target_date.isoformat(),
        "tasks": day_tasks,
        "overdue_tasks": overdue_tasks,
        "unscheduled_tasks": unscheduled_high_priority,
        "reminders": day_reminders,
        "upcoming_tasks": upcoming_tasks,
    }


def get_month_overview(
    db: Session,
    user_id: int,
    year: int,
    month: int,
    tz_offset_minutes: int = 0,
    timezone_name: Optional[str] = None,
) -> dict:
    """Return all tasks (with due_date) and reminders in the given calendar month."""
    month_start = date(year, month, 1)
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)

    utc_start, _ = _utc_day_bounds(month_start, tz_offset_minutes, timezone_name)
    utc_end, _ = _utc_day_bounds(next_month, tz_offset_minutes, timezone_name)

    tasks = (
        db.query(Task)
        .filter(
            Task.user_id == user_id,
            Task.due_date.is_not(None),
            Task.due_date >= utc_start,
            Task.due_date < utc_end,
        )
        .order_by(Task.due_date.asc())
        .all()
    )

    reminders = (
        db.query(Reminder)
        .filter(
            Reminder.user_id == user_id,
            Reminder.remind_at >= utc_start,
            Reminder.remind_at < utc_end,
        )
        .order_by(Reminder.remind_at.asc())
        .all()
    )

    return {
        "year": year,
        "month": month,
        "tasks": tasks,
        "reminders": reminders,
    }
