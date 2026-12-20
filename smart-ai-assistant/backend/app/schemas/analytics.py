"""Analytics and dashboard summary schemas."""

from typing import Optional
from pydantic import BaseModel

from app.schemas.common import UTCDatetime
from app.schemas.reminder import ReminderResponse
from app.schemas.task import TaskResponse


class DailyProductivityPoint(BaseModel):
    date: str
    label: str
    completed: int
    created: int


class PeriodProductivityPoint(BaseModel):
    period: str
    completed: int
    total: int
    completion_rate: float


class PriorityBreakdown(BaseModel):
    high: int
    medium: int
    low: int


class ActivityItem(BaseModel):
    id: str
    type: str
    title: str
    subtitle: str
    timestamp: UTCDatetime


class AnalyticsOverviewResponse(BaseModel):
    total_tasks: int
    completed_tasks: int
    pending_tasks: int
    in_progress_tasks: int
    overdue_tasks: int
    completion_percentage: float
    upcoming_reminders_count: int
    delivered_reminders_count: int
    priority_breakdown: PriorityBreakdown
    daily_productivity: list[DailyProductivityPoint]
    weekly_productivity: list[PeriodProductivityPoint]
    monthly_productivity: list[PeriodProductivityPoint]
    upcoming_reminders: list[ReminderResponse]
    today_tasks: list[TaskResponse]
    recent_activity: list[ActivityItem]
