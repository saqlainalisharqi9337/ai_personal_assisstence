"""OpenAI function/tool schemas, strict Pydantic argument validation, and DB execution."""

from datetime import date, datetime, time, timedelta, timezone
import json
from typing import Any, Literal, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.services import reminder_service, schedule_service, task_service
from app.utils.time_utils import utcnow_naive


def _parse_ai_datetime(
    raw: str,
    tz_offset_minutes: int,
    default_hour: int = 18,
    timezone_name: str = "UTC",
) -> datetime:
    """
    Parse an ISO-8601 date or datetime string from AI tool arguments into UTC-naive datetime.
    Naive strings are interpreted in the user's IANA timezone, including DST rules.
    """
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"

    if timezone_name == "UTC" and tz_offset_minutes:
        user_timezone = timezone(timedelta(minutes=-tz_offset_minutes))
    else:
        try:
            user_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("A valid user IANA timezone is required.") from exc

    if len(cleaned) == 10 and cleaned[4] == "-" and cleaned[7] == "-":
        d = date.fromisoformat(cleaned)
        local_dt = datetime.combine(d, time(hour=default_hour, minute=0))
        local_aware = local_dt.replace(tzinfo=user_timezone)
        utc_dt = local_aware.astimezone(timezone.utc)
        if utc_dt.astimezone(user_timezone).replace(tzinfo=None) != local_dt:
            raise ValueError("That local time does not exist because of a daylight-saving transition.")
        return utc_dt.replace(tzinfo=None)

    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is not None:
        from app.utils.time_utils import ensure_utc_naive
        return ensure_utc_naive(dt)
    # Naive datetime is a user's local wall-clock time, not a fixed UTC offset.
    local_dt = dt.replace(tzinfo=user_timezone)
    utc_dt = local_dt.astimezone(timezone.utc)
    if utc_dt.astimezone(user_timezone).replace(tzinfo=None) != dt:
        raise ValueError("That local time does not exist because of a daylight-saving transition.")
    return utc_dt.replace(tzinfo=None)


def _format_local_iso(
    dt: Optional[datetime],
    tz_offset_minutes: int,
    timezone_name: str = "UTC",
) -> Optional[str]:
    if dt is None:
        return None
    if timezone_name == "UTC" and tz_offset_minutes:
        local_dt = dt - timedelta(minutes=tz_offset_minutes)
    else:
        try:
            user_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise HTTPException(status_code=400, detail="Invalid IANA timezone name.") from exc
        local_dt = (
            dt.replace(tzinfo=timezone.utc)
            .astimezone(user_timezone)
            .replace(tzinfo=None)
        )
    return local_dt.strftime("%Y-%m-%d %H:%M")


# --- Strict Pydantic Argument Validators ---

class AddTaskArgs(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    category: Optional[str] = Field(default=None, max_length=80)
    due_date: Optional[str] = Field(default=None, max_length=64)
    priority: Literal["low", "medium", "high"] = "medium"

    @field_validator("title")
    @classmethod
    def non_empty_title(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Task title cannot be empty.")
        return s


class GetTasksArgs(BaseModel):
    status: Optional[Literal["all", "pending", "in_progress", "completed", "overdue"]] = "all"
    priority: Optional[Literal["all", "low", "medium", "high"]] = "all"


class TaskIdArgs(BaseModel):
    task_id: int = Field(..., gt=0)


class UpdateTaskArgs(BaseModel):
    task_id: int = Field(..., gt=0)
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    category: Optional[str] = Field(default=None, max_length=80)
    due_date: Optional[str] = Field(default=None, max_length=64)
    priority: Optional[Literal["low", "medium", "high"]] = None
    status: Optional[Literal["pending", "in_progress", "completed"]] = None


class CreateReminderArgs(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    remind_at: str = Field(..., min_length=10, max_length=64)
    recurrence_rule: Literal["none", "daily", "weekly", "custom"] = "none"
    recurrence_interval_days: int = Field(default=1, ge=1, le=365)
    timezone_name: Optional[str] = Field(default=None, min_length=1, max_length=64)

    @field_validator("title")
    @classmethod
    def non_empty_title(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Reminder title cannot be empty.")
        return s


class GetRemindersArgs(BaseModel):
    status: Optional[Literal["all", "pending", "delivered", "dismissed", "completed"]] = "all"


class ReminderIdArgs(BaseModel):
    reminder_id: int = Field(..., gt=0)


class GetDailyScheduleArgs(BaseModel):
    date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


def _validate_timezone_name(timezone_name: Optional[str]) -> Optional[str]:
    if timezone_name is None:
        return None
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("Please provide a valid IANA timezone name.") from exc
    return timezone_name


# --- OpenAI Tool Definitions ---

OPENAI_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "add_task",
            "description": "Create a new task in the user's database.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short, clear task title."},
                    "description": {"type": "string", "description": "Optional details or notes for the task."},
                    "category": {"type": "string", "description": "Optional task category, such as school or personal."},
                    "due_date": {
                        "type": "string",
                        "description": "Optional due date/time in ISO-8601 format (e.g. '2026-12-15' or '2026-12-15T17:00:00').",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["low", "medium", "high"],
                        "description": "Task priority level.",
                    },
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_tasks",
            "description": "Retrieve the user's tasks from the database, optionally filtered by status.",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["all", "pending", "in_progress", "completed", "overdue"],
                        "description": "Filter tasks by status. Defaults to 'all'.",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["all", "low", "medium", "high"],
                        "description": "Optional priority filter.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Mark an existing task as completed by its numeric task_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "Numeric ID of the task to complete."},
                },
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_task",
            "description": "Update an existing task's title, description, priority, status, or due date.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "Numeric ID of the task."},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "category": {"type": "string"},
                    "due_date": {"type": "string", "description": "ISO-8601 date or datetime."},
                    "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]},
                },
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_task",
            "description": "Permanently delete a task by its numeric task_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "Numeric ID of the task to delete."},
                },
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_reminder",
            "description": "Schedule a timed reminder for the user in the database and background scheduler.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "What to remind the user about."},
                    "remind_at": {
                        "type": "string",
                        "description": "ISO-8601 datetime when the reminder should fire (e.g. '2026-12-14T21:00:00').",
                    },
                    "recurrence_rule": {
                        "type": "string",
                        "enum": ["none", "daily", "weekly", "custom"],
                        "description": "Optional recurrence schedule.",
                    },
                    "recurrence_interval_days": {
                        "type": "integer",
                        "description": "For custom recurrence, repeat every this many days.",
                    },
                    "timezone_name": {
                        "type": "string",
                        "description": "User IANA timezone, e.g. America/New_York.",
                    },
                },
                "required": ["title", "remind_at"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_reminders",
            "description": "Retrieve the user's reminders from the database.",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["all", "pending", "delivered", "dismissed", "completed"],
                        "description": "Optional status filter.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_reminder",
            "description": "Delete a reminder by its numeric reminder_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reminder_id": {"type": "integer", "description": "Numeric ID of the reminder to delete."},
                },
                "required": ["reminder_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_daily_schedule",
            "description": "Get the user's tasks, overdue tasks, and reminders for a given date (defaults to today).",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {
                        "type": "string",
                        "description": "Optional date in YYYY-MM-DD format. Defaults to user's today.",
                    },
                },
                "required": [],
            },
        },
    },
]


def execute_tool_call(
    db: Session,
    user_id: int,
    tool_name: str,
    raw_arguments: str,
    tz_offset_minutes: int = 0,
    timezone_name: str = "UTC",
) -> tuple[dict[str, Any], bool, dict[str, Any]]:
    """
    Validate tool arguments and execute the requested backend operation scoped to user_id.
    Returns (parsed_arguments, success_flag, result_dict).
    """
    try:
        args_dict = json.loads(raw_arguments) if raw_arguments else {}
        if not isinstance(args_dict, dict):
            return {}, False, {"success": False, "error": "Tool arguments must be a JSON object."}
    except json.JSONDecodeError as exc:
        return {}, False, {"success": False, "error": f"Invalid JSON arguments: {exc}"}

    try:
        if tool_name == "add_task":
            parsed = AddTaskArgs(**args_dict)
            due_dt = (
                _parse_ai_datetime(parsed.due_date, tz_offset_minutes, timezone_name=timezone_name)
                if parsed.due_date
                else None
            )
            task = task_service.create_task(
                db=db,
                user_id=user_id,
                title=parsed.title,
                description=parsed.description,
                category=parsed.category,
                priority=parsed.priority,
                due_date=due_dt,
            )
            return (
                parsed.model_dump(),
                True,
                {
                    "success": True,
                    "task": {
                        "id": task.id,
                        "title": task.title,
                        "description": task.description,
                        "category": task.category,
                        "priority": task.priority,
                        "status": task.status,
                        "due_date_local": _format_local_iso(task.due_date, tz_offset_minutes, timezone_name),
                    },
                },
            )

        if tool_name == "get_tasks":
            parsed = GetTasksArgs(**args_dict)
            tasks = task_service.list_tasks(
                db=db,
                user_id=user_id,
                status_filter=parsed.status,
                priority_filter=parsed.priority,
            )
            return (
                parsed.model_dump(),
                True,
                {
                    "success": True,
                    "count": len(tasks),
                    "tasks": [
                        {
                            "id": t.id,
                            "title": t.title,
                            "description": t.description,
                            "category": t.category,
                            "priority": t.priority,
                            "status": (
                                "overdue"
                                if t.status != "completed"
                                and t.due_date is not None
                                and t.due_date < utcnow_naive()
                                else t.status
                            ),
                            "due_date": _format_local_iso(t.due_date, tz_offset_minutes, timezone_name),
                        }
                        for t in tasks
                    ],
                },
            )

        if tool_name == "complete_task":
            parsed = TaskIdArgs(**args_dict)
            task = task_service.complete_task(db=db, user_id=user_id, task_id=parsed.task_id)
            return (
                parsed.model_dump(),
                True,
                {
                    "success": True,
                    "task": {"id": task.id, "title": task.title, "status": task.status},
                },
            )

        if tool_name == "update_task":
            parsed = UpdateTaskArgs(**args_dict)
            due_dt = (
                _parse_ai_datetime(parsed.due_date, tz_offset_minutes, timezone_name=timezone_name)
                if parsed.due_date
                else None
            )
            task = task_service.update_task(
                db=db,
                user_id=user_id,
                task_id=parsed.task_id,
                title=parsed.title,
                description=parsed.description,
                category=parsed.category,
                priority=parsed.priority,
                status_val=parsed.status,
                due_date=due_dt,
            )
            return (
                parsed.model_dump(),
                True,
                {
                    "success": True,
                    "task": {
                        "id": task.id,
                        "title": task.title,
                        "priority": task.priority,
                        "category": task.category,
                        "status": task.status,
                        "due_date_local": _format_local_iso(task.due_date, tz_offset_minutes, timezone_name),
                    },
                },
            )

        if tool_name == "delete_task":
            parsed = TaskIdArgs(**args_dict)
            result = task_service.delete_task(db=db, user_id=user_id, task_id=parsed.task_id)
            return parsed.model_dump(), True, {"success": True, **result}

        if tool_name == "create_reminder":
            parsed = CreateReminderArgs(**args_dict)
            effective_timezone = _validate_timezone_name(parsed.timezone_name or timezone_name)
            if effective_timezone is None:
                raise ValueError("A valid user timezone is required.")
            remind_dt = _parse_ai_datetime(
                parsed.remind_at,
                tz_offset_minutes,
                default_hour=9,
                timezone_name=effective_timezone,
            )
            reminder = reminder_service.create_reminder(
                db=db,
                user_id=user_id,
                title=parsed.title,
                remind_at=remind_dt,
                recurrence_rule=parsed.recurrence_rule,
                recurrence_interval_days=parsed.recurrence_interval_days,
                timezone_name=effective_timezone,
            )
            return (
                parsed.model_dump(),
                True,
                {
                    "success": True,
                    "reminder": {
                        "id": reminder.id,
                        "title": reminder.title,
                        "remind_at_local": _format_local_iso(reminder.remind_at, tz_offset_minutes, timezone_name),
                        "status": reminder.status,
                        "recurrence_rule": reminder.recurrence_rule,
                    },
                },
            )

        if tool_name == "get_reminders":
            parsed = GetRemindersArgs(**args_dict)
            reminders = reminder_service.list_reminders(
                db=db, user_id=user_id, status_filter=parsed.status
            )
            return (
                parsed.model_dump(),
                True,
                {
                    "success": True,
                    "count": len(reminders),
                    "reminders": [
                        {
                            "id": r.id,
                            "title": r.title,
                            "remind_at_local": _format_local_iso(r.remind_at, tz_offset_minutes, timezone_name),
                            "status": r.status,
                        }
                        for r in reminders
                    ],
                },
            )

        if tool_name == "delete_reminder":
            parsed = ReminderIdArgs(**args_dict)
            result = reminder_service.delete_reminder(
                db=db, user_id=user_id, reminder_id=parsed.reminder_id
            )
            return parsed.model_dump(), True, {"success": True, **result}

        if tool_name == "get_daily_schedule":
            parsed = GetDailyScheduleArgs(**args_dict)
            target_d = date.fromisoformat(parsed.date) if parsed.date else None
            sched = schedule_service.get_daily_schedule(
                db=db,
                user_id=user_id,
                target_date=target_d,
                tz_offset_minutes=tz_offset_minutes,
                timezone_name=timezone_name,
            )
            return (
                parsed.model_dump(),
                True,
                {
                    "success": True,
                    "date": sched["date"],
                    "tasks_due": [
                        {
                            "id": t.id,
                            "title": t.title,
                            "priority": t.priority,
                            "status": t.status,
                            "due_date_local": _format_local_iso(t.due_date, tz_offset_minutes, timezone_name),
                        }
                        for t in sched["tasks"]
                    ],
                    "overdue_tasks": [
                        {
                            "id": t.id,
                            "title": t.title,
                            "priority": t.priority,
                            "due_date_local": _format_local_iso(t.due_date, tz_offset_minutes, timezone_name),
                        }
                        for t in sched["overdue_tasks"]
                    ],
                    "unscheduled_tasks": [
                        {
                            "id": t.id,
                            "title": t.title,
                            "priority": t.priority,
                            "status": t.status,
                        }
                        for t in sched["unscheduled_tasks"]
                    ],
                    "reminders": [
                        {
                            "id": r.id,
                            "title": r.title,
                            "remind_at_local": _format_local_iso(r.remind_at, tz_offset_minutes, timezone_name),
                            "status": r.status,
                        }
                        for r in sched["reminders"]
                    ],
                    "upcoming_tasks": [
                        {
                            "id": t.id,
                            "title": t.title,
                            "priority": t.priority,
                            "status": t.status,
                            "due_date_local": _format_local_iso(t.due_date, tz_offset_minutes, timezone_name),
                        }
                        for t in sched["upcoming_tasks"]
                    ],
                },
            )

        return args_dict, False, {"success": False, "error": f"Unknown tool: {tool_name}"}

    except (ValidationError, ValueError) as exc:
        return args_dict, False, {"success": False, "error": f"Invalid parameters: {exc}"}
    except HTTPException as exc:
        return args_dict, False, {"success": False, "error": exc.detail}
    except Exception as exc:
        return args_dict, False, {"success": False, "error": f"Execution failed: {str(exc)}"}
