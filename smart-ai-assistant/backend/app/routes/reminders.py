"""Reminder CRUD and real-time SSE notification stream endpoints."""

import asyncio
import json
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.reminder import ReminderCreate, ReminderResponse, ReminderUpdate
from app.scheduler.reminder_scheduler import broadcaster
from app.services import reminder_service
from app.utils.rate_limit import limit_general
from app.utils.security import get_current_user, get_current_user_sse

router = APIRouter(
    prefix="/api/reminders",
    tags=["Reminders"],
)


@router.get("", response_model=list[ReminderResponse], dependencies=[Depends(limit_general)])
def get_reminders(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List reminders for the authenticated user."""
    return reminder_service.list_reminders(db, current_user.id, status_filter=status_filter)


@router.get("/alerts", response_model=list[ReminderResponse], dependencies=[Depends(limit_general)])
def get_unacknowledged_alerts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Fetch delivered reminders that have not yet been acknowledged in the UI."""
    return reminder_service.get_unacknowledged_alerts(db, current_user.id)


@router.post("/alerts/{reminder_id}/ack", response_model=ReminderResponse, dependencies=[Depends(limit_general)])
def acknowledge_alert(
    reminder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Acknowledge a delivered reminder notification."""
    return reminder_service.acknowledge_alert(db, current_user.id, reminder_id)


@router.get("/stream")
async def stream_reminder_notifications(
    current_user: User = Depends(get_current_user_sse),
):
    """Server-Sent Events stream delivering real-time reminder alerts to the user."""
    loop = asyncio.get_running_loop()
    queue = broadcaster.subscribe(current_user.id, loop)

    async def event_generator():
        try:
            yield "event: connected\ndata: {\"status\":\"listening\"}\n\n"
            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=25.0)
                    event_name = "task_due" if payload.get("kind") == "task" else "reminder"
                    yield f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            broadcaster.unsubscribe(current_user.id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("", response_model=ReminderResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(limit_general)])
def create_reminder(
    payload: ReminderCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new scheduled reminder."""
    return reminder_service.create_reminder(
        db=db,
        user_id=current_user.id,
        title=payload.title,
        remind_at=payload.remind_at,
        recurrence_rule=payload.recurrence_rule,
        recurrence_interval_days=payload.recurrence_interval_days,
        timezone_name=payload.timezone_name,
    )


@router.patch("/{reminder_id}", response_model=ReminderResponse, dependencies=[Depends(limit_general)])
def update_reminder(
    reminder_id: int,
    payload: ReminderUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update an existing reminder."""
    return reminder_service.update_reminder(
        db=db,
        user_id=current_user.id,
        reminder_id=reminder_id,
        title=payload.title,
        remind_at=payload.remind_at,
        status_val=payload.status,
        recurrence_rule=payload.recurrence_rule,
        recurrence_interval_days=payload.recurrence_interval_days,
        timezone_name=payload.timezone_name,
    )


@router.post("/{reminder_id}/snooze", response_model=ReminderResponse, dependencies=[Depends(limit_general)])
def snooze_reminder(
    reminder_id: int,
    minutes: int = Query(default=10, ge=5, le=60),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Snooze a reminder by one of the supported durations."""
    return reminder_service.snooze_reminder(db, current_user.id, reminder_id, minutes)


@router.post("/{reminder_id}/complete", response_model=ReminderResponse, dependencies=[Depends(limit_general)])
def complete_reminder(
    reminder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mark a reminder completed."""
    return reminder_service.complete_reminder(db, current_user.id, reminder_id)


@router.post("/{reminder_id}/deliver", response_model=ReminderResponse, dependencies=[Depends(limit_general)])
def mark_delivered(
    reminder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Manually mark a reminder as delivered."""
    return reminder_service.mark_delivered(db, current_user.id, reminder_id)


@router.delete("/{reminder_id}", dependencies=[Depends(limit_general)])
def delete_reminder(
    reminder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a reminder."""
    return reminder_service.delete_reminder(db, current_user.id, reminder_id)
