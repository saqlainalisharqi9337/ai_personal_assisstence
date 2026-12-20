"""APScheduler background reminder processor with SSE broadcast and duplicate protection."""

import asyncio
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import logging
import threading
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import update

from app.database import SessionLocal
from app.models.reminder import Reminder
from app.models.task import Task
from app.utils.time_utils import utcnow_naive

logger = logging.getLogger(__name__)


class ReminderBroadcaster:
    """Thread-safe pub/sub bridge from APScheduler thread to async SSE streams."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[int, list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = defaultdict(list)

    def subscribe(self, user_id: int, loop: asyncio.AbstractEventLoop) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=50)
        with self._lock:
            self._subscribers[user_id].append((loop, queue))
        return queue

    def unsubscribe(self, user_id: int, queue: asyncio.Queue) -> None:
        with self._lock:
            entries = self._subscribers.get(user_id, [])
            self._subscribers[user_id] = [item for item in entries if item[1] is not queue]
            if not self._subscribers[user_id]:
                self._subscribers.pop(user_id, None)

    def publish(self, user_id: int, payload: dict[str, Any]) -> None:
        with self._lock:
            targets = list(self._subscribers.get(user_id, []))
        for loop, queue in targets:
            if not loop.is_closed():
                loop.call_soon_threadsafe(self._safe_put, queue, payload)

    @staticmethod
    def _safe_put(queue: asyncio.Queue, payload: dict[str, Any]) -> None:
        if queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            pass


broadcaster = ReminderBroadcaster()


def _next_recurring_time(reminder: Reminder, now: datetime) -> datetime:
    """Return the next occurrence in the reminder owner's local timezone."""
    zone = ZoneInfo(reminder.timezone_name)
    anchor = reminder.recurrence_anchor_at or reminder.remind_at
    local_anchor = anchor.replace(tzinfo=timezone.utc).astimezone(zone)
    interval_days = {
        "daily": 1,
        "weekly": 7,
        "custom": reminder.recurrence_interval_days,
    }.get(reminder.recurrence_rule)
    if interval_days is None:
        raise ValueError(f"Unsupported recurrence rule: {reminder.recurrence_rule}")

    next_local = local_anchor + timedelta(days=interval_days)
    next_utc = next_local.astimezone(timezone.utc).replace(tzinfo=None)
    while next_utc <= now:
        next_local += timedelta(days=interval_days)
        next_utc = next_local.astimezone(timezone.utc).replace(tzinfo=None)
    return next_utc


def process_due_reminders() -> int:
    """
    Find pending reminders whose remind_at <= now, atomically mark delivered,
    and publish notifications to connected SSE subscribers.
    """
    db = SessionLocal()
    delivered_count = 0
    try:
        now = utcnow_naive()
        due_reminders = (
            db.query(Reminder)
            .filter(Reminder.status == "pending", Reminder.remind_at <= now)
            .order_by(Reminder.remind_at.asc())
            .all()
        )

        for rem in due_reminders:
            next_time = None
            if rem.recurrence_rule != "none":
                try:
                    next_time = _next_recurring_time(rem, now)
                except (ValueError, KeyError) as exc:
                    logger.error(
                        "Could not calculate next recurrence for reminder id=%s: %s",
                        rem.id,
                        exc,
                    )

            stmt = (
                update(Reminder)
                .where(
                    Reminder.id == rem.id,
                    Reminder.status == "pending",
                    Reminder.remind_at <= now,
                )
                .values(status="delivered", notified_at=now)
            )
            result = db.execute(stmt)

            if result.rowcount == 1:
                if next_time is not None:
                    db.add(
                        Reminder(
                            user_id=rem.user_id,
                            title=rem.title,
                            remind_at=next_time,
                            recurrence_rule=rem.recurrence_rule,
                            recurrence_interval_days=rem.recurrence_interval_days,
                            timezone_name=rem.timezone_name,
                            recurrence_anchor_at=next_time,
                            status="pending",
                            notified_at=None,
                            acknowledged=False,
                            created_at=now,
                        )
                    )
                db.commit()
                delivered_count += 1
                payload = {
                    "id": rem.id,
                    "kind": "reminder",
                    "user_id": rem.user_id,
                    "title": rem.title,
                    "remind_at": rem.remind_at.isoformat() + "Z",
                    "notified_at": now.isoformat() + "Z",
                    "status": "delivered",
                }
                broadcaster.publish(rem.user_id, payload)
                logger.info("Delivered reminder id=%s for user_id=%s", rem.id, rem.user_id)
            else:
                db.rollback()

        # Also notify users when a pending/in_progress task reaches its due time
        recent_cutoff = now - timedelta(hours=24)
        due_tasks = (
            db.query(Task)
            .filter(
                Task.status.in_(["pending", "in_progress"]),
                Task.due_date.is_not(None),
                Task.due_date <= now,
                Task.due_date >= recent_cutoff,
                Task.notified_at.is_(None),
            )
            .order_by(Task.due_date.asc())
            .all()
        )
        for task in due_tasks:
            stmt = (
                update(Task)
                .where(Task.id == task.id, Task.notified_at.is_(None))
                .values(notified_at=now)
            )
            result = db.execute(stmt)
            db.commit()
            if result.rowcount == 1:
                payload = {
                    "id": f"task-{task.id}",
                    "kind": "task",
                    "task_id": task.id,
                    "user_id": task.user_id,
                    "title": task.title,
                    "priority": task.priority,
                    "due_date": task.due_date.isoformat() + "Z",
                    "notified_at": now.isoformat() + "Z",
                }
                broadcaster.publish(task.user_id, payload)
                logger.info("Delivered due-task alert task_id=%s for user_id=%s", task.id, task.user_id)
    except Exception:
        db.rollback()
        logger.exception("Error while processing due reminders")
    finally:
        db.close()

    return delivered_count


class ReminderSchedulerManager:
    """Manages APScheduler lifecycle inside FastAPI lifespan."""

    def __init__(self) -> None:
        self._scheduler: BackgroundScheduler | None = None

    def start(self) -> None:
        if self._scheduler and self._scheduler.running:
            return
        self._scheduler = BackgroundScheduler(timezone="UTC")
        self._scheduler.add_job(
            process_due_reminders,
            trigger="interval",
            seconds=10,
            id="process_due_reminders",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self._scheduler.start()
        # Run immediately once on startup to catch any reminders missed while server was offline
        process_due_reminders()
        logger.info("ReminderScheduler started (10s interval)")

    def shutdown(self) -> None:
        if self._scheduler and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            logger.info("ReminderScheduler stopped")


scheduler_manager = ReminderSchedulerManager()
