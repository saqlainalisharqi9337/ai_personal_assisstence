"""Calendar view, daily schedule, and AI daily planner endpoints."""

from datetime import date
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.assistant import generate_ai_daily_plan
from app.database import get_db
from app.models.user import User
from app.schemas.chat import PlanDayRequest, PlanDayResponse
from app.schemas.reminder import ReminderResponse
from app.schemas.task import TaskResponse
from app.services import schedule_service
from app.utils.rate_limit import limit_ai, limit_general
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/calendar", tags=["Calendar"])


class MonthOverviewResponse(BaseModel):
    year: int
    month: int
    tasks: list[TaskResponse]
    reminders: list[ReminderResponse]


class DailyScheduleResponse(BaseModel):
    date: str
    tasks: list[TaskResponse]
    overdue_tasks: list[TaskResponse]
    unscheduled_tasks: list[TaskResponse]
    reminders: list[ReminderResponse]
    upcoming_tasks: list[TaskResponse] = []


@router.get("/month", response_model=MonthOverviewResponse, dependencies=[Depends(limit_general)])
def get_month(
    year: int = Query(..., ge=2000, le=2100),
    month: int = Query(..., ge=1, le=12),
    tz_offset_minutes: int = Query(default=0, ge=-840, le=840),
    timezone_name: str | None = Query(default=None, max_length=64),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return tasks and reminders falling within the given month."""
    return schedule_service.get_month_overview(
        db=db,
        user_id=current_user.id,
        year=year,
        month=month,
        tz_offset_minutes=tz_offset_minutes,
        timezone_name=timezone_name,
    )


@router.get("/day", response_model=DailyScheduleResponse, dependencies=[Depends(limit_general)])
def get_day(
    target_date: date = Query(..., alias="date"),
    tz_offset_minutes: int = Query(default=0, ge=-840, le=840),
    timezone_name: str | None = Query(default=None, max_length=64),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return tasks, overdue tasks, and reminders for a specific local date."""
    return schedule_service.get_daily_schedule(
        db=db,
        user_id=current_user.id,
        target_date=target_date,
        tz_offset_minutes=tz_offset_minutes,
        timezone_name=timezone_name,
    )


@router.post("/plan-day", response_model=PlanDayResponse, dependencies=[Depends(limit_ai)])
def plan_day(
    payload: PlanDayRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate an AI-suggested daily schedule from the user's tasks and reminders."""
    return generate_ai_daily_plan(
        db=db,
        user=current_user,
        target_date_str=payload.date,
        tz_offset_minutes=payload.timezone_offset_minutes,
        timezone_name=payload.timezone_name,
    )
