"""Productivity analytics calculations scoped to user_id."""

from collections import defaultdict
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.reminder import Reminder
from app.models.task import Task
from app.schemas.analytics import (
    ActivityItem,
    AnalyticsOverviewResponse,
    DailyProductivityPoint,
    PeriodProductivityPoint,
    PriorityBreakdown,
)
from app.utils.time_utils import utcnow_naive


def get_analytics_overview(
    db: Session,
    user_id: int,
    tz_offset_minutes: int = 0,
) -> AnalyticsOverviewResponse:
    """Compute real-time task, reminder, and productivity analytics for user_id."""
    now_utc = utcnow_naive()
    now_local = now_utc - timedelta(minutes=tz_offset_minutes)
    today_local = now_local.date()

    tasks = db.query(Task).filter(Task.user_id == user_id).all()
    reminders = db.query(Reminder).filter(Reminder.user_id == user_id).all()
    conversations = (
        db.query(Conversation)
        .filter(Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc())
        .limit(5)
        .all()
    )

    total_tasks = len(tasks)
    completed_tasks = sum(1 for t in tasks if t.status == "completed")
    in_progress_tasks = sum(1 for t in tasks if t.status == "in_progress")
    pending_tasks = sum(1 for t in tasks if t.status == "pending")
    overdue_tasks = sum(
        1
        for t in tasks
        if t.status != "completed" and t.due_date is not None and t.due_date < now_utc
    )
    completion_percentage = round((completed_tasks / total_tasks) * 100, 1) if total_tasks else 0.0

    priority_breakdown = PriorityBreakdown(
        high=sum(1 for t in tasks if t.priority == "high"),
        medium=sum(1 for t in tasks if t.priority == "medium"),
        low=sum(1 for t in tasks if t.priority == "low"),
    )

    # Daily productivity over the last 14 local days
    daily_completed = defaultdict(int)
    daily_created = defaultdict(int)

    for task in tasks:
        created_local = (task.created_at - timedelta(minutes=tz_offset_minutes)).date()
        daily_created[created_local] += 1
        if task.status == "completed":
            comp_dt = task.completed_at or task.updated_at
            comp_local = (comp_dt - timedelta(minutes=tz_offset_minutes)).date()
            daily_completed[comp_local] += 1

    daily_points: list[DailyProductivityPoint] = []
    for offset in range(13, -1, -1):
        d = today_local - timedelta(days=offset)
        daily_points.append(
            DailyProductivityPoint(
                date=d.isoformat(),
                label=d.strftime("%b %d"),
                completed=daily_completed[d],
                created=daily_created[d],
            )
        )

    # Weekly productivity (last 6 weeks including current week)
    current_week_start = today_local - timedelta(days=today_local.weekday())
    weekly_points: list[PeriodProductivityPoint] = []
    for w_idx in range(5, -1, -1):
        w_start = current_week_start - timedelta(days=7 * w_idx)
        w_end = w_start + timedelta(days=7)
        w_completed = 0
        w_created = 0
        for d_offset in range(7):
            day = w_start + timedelta(days=d_offset)
            w_completed += daily_completed[day]
            w_created += daily_created[day]
        denom = max(w_created, w_completed, 1)
        rate = round(min(100.0, (w_completed / denom) * 100), 1) if (w_created or w_completed) else 0.0
        weekly_points.append(
            PeriodProductivityPoint(
                period=w_start.strftime("%b %d"),
                completed=w_completed,
                total=w_created,
                completion_rate=rate,
            )
        )

    # Monthly productivity (last 6 months)
    monthly_points: list[PeriodProductivityPoint] = []
    cur_year, cur_month = today_local.year, today_local.month
    months = []
    for i in range(5, -1, -1):
        m = cur_month - i
        y = cur_year
        while m <= 0:
            m += 12
            y -= 1
        months.append((y, m))

    for y, m in months:
        m_completed = sum(
            count for d, count in daily_completed.items() if d.year == y and d.month == m
        )
        m_created = sum(
            count for d, count in daily_created.items() if d.year == y and d.month == m
        )
        denom = max(m_created, m_completed, 1)
        rate = round(min(100.0, (m_completed / denom) * 100), 1) if (m_created or m_completed) else 0.0
        label = datetime(y, m, 1).strftime("%b %Y")
        monthly_points.append(
            PeriodProductivityPoint(
                period=label,
                completed=m_completed,
                total=m_created,
                completion_rate=rate,
            )
        )

    upcoming_reminders = sorted(
        [r for r in reminders if r.status == "pending"],
        key=lambda r: r.remind_at,
    )[:6]
    upcoming_reminders_count = sum(1 for r in reminders if r.status == "pending")
    delivered_reminders_count = sum(1 for r in reminders if r.status == "delivered")

    # Today's tasks (due today local or pending high-priority if none due today)
    today_start_utc = datetime.combine(today_local, datetime.min.time()) + timedelta(
        minutes=tz_offset_minutes
    )
    today_end_utc = today_start_utc + timedelta(days=1)

    today_tasks = [
        t
        for t in tasks
        if t.due_date is not None and today_start_utc <= t.due_date < today_end_utc
    ]
    today_tasks.sort(key=lambda t: t.due_date or now_utc)

    # Recent activity feed combining tasks, reminders, and AI chats
    activities: list[ActivityItem] = []
    for t in sorted(tasks, key=lambda x: x.updated_at, reverse=True)[:6]:
        action_label = "Completed task" if t.status == "completed" else "Task updated"
        activities.append(
            ActivityItem(
                id=f"task-{t.id}",
                type="task",
                title=t.title,
                subtitle=f"{action_label} • {t.priority.capitalize()} priority",
                timestamp=t.updated_at,
            )
        )
    for r in sorted(reminders, key=lambda x: x.notified_at or x.created_at, reverse=True)[:4]:
        subtitle = "Reminder delivered" if r.status == "delivered" else "Reminder scheduled"
        activities.append(
            ActivityItem(
                id=f"reminder-{r.id}",
                type="reminder",
                title=r.title,
                subtitle=subtitle,
                timestamp=r.notified_at or r.created_at,
            )
        )
    for c in conversations[:3]:
        activities.append(
            ActivityItem(
                id=f"chat-{c.id}",
                type="chat",
                title=c.title,
                subtitle="AI Conversation",
                timestamp=c.updated_at,
            )
        )

    activities.sort(key=lambda a: a.timestamp, reverse=True)

    return AnalyticsOverviewResponse(
        total_tasks=total_tasks,
        completed_tasks=completed_tasks,
        pending_tasks=pending_tasks,
        in_progress_tasks=in_progress_tasks,
        overdue_tasks=overdue_tasks,
        completion_percentage=completion_percentage,
        upcoming_reminders_count=upcoming_reminders_count,
        delivered_reminders_count=delivered_reminders_count,
        priority_breakdown=priority_breakdown,
        daily_productivity=daily_points,
        weekly_productivity=weekly_points,
        monthly_productivity=monthly_points,
        upcoming_reminders=upcoming_reminders,
        today_tasks=today_tasks,
        recent_activity=activities[:10],
    )
