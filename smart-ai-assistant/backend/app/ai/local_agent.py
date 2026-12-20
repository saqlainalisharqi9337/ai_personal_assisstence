"""Built-in zero-key personal assistant agent using real SQLite tools."""

from datetime import date, datetime, time, timedelta, timezone
import json
import re
from typing import Any, Optional
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.ai.tools import execute_tool_call
from app.models.user import User
from app.schemas.chat import PlanDayResponse, ScheduleBlock, ToolExecutionLog
from app.services import schedule_service
from app.utils.time_utils import utcnow_naive

_WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def _current_local_dt(tz_offset_minutes: int, local_time_iso: Optional[str]) -> datetime:
    if local_time_iso:
        try:
            cleaned = local_time_iso.replace("Z", "")
            return datetime.fromisoformat(cleaned[:19])
        except ValueError:
            pass
    return utcnow_naive() - timedelta(minutes=tz_offset_minutes)


def _extract_date(text: str, now_local: datetime) -> tuple[Optional[date], str]:
    """Extract a date reference from text and return (date_or_none, remaining_text)."""
    working = text

    iso_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", working)
    if iso_match:
        try:
            parsed = date.fromisoformat(iso_match.group(1))
            working = (working[: iso_match.start()] + " " + working[iso_match.end() :]).strip()
            return parsed, working
        except ValueError:
            pass

    in_days = re.search(r"\bin\s+(\d+)\s+days?\b", working, flags=re.IGNORECASE)
    if in_days:
        days = int(in_days.group(1))
        working = (working[: in_days.start()] + " " + working[in_days.end() :]).strip()
        return now_local.date() + timedelta(days=days), working

    if re.search(r"\btomorrow\b", working, flags=re.IGNORECASE):
        working = re.sub(r"\b(for|by|on)?\s*tomorrow\b", "", working, flags=re.IGNORECASE).strip()
        return now_local.date() + timedelta(days=1), working

    if re.search(r"\b(today|tonight)\b", working, flags=re.IGNORECASE):
        working = re.sub(r"\b(for|by|on)?\s*(today|tonight)\b", "", working, flags=re.IGNORECASE).strip()
        return now_local.date(), working

    weekday_match = re.search(
        r"\b(?:next\s+|on\s+|this\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        working,
        flags=re.IGNORECASE,
    )
    if weekday_match:
        target_wd = _WEEKDAYS[weekday_match.group(1).lower()]
        delta = (target_wd - now_local.weekday()) % 7
        if delta == 0:
            delta = 7
        working = (working[: weekday_match.start()] + " " + working[weekday_match.end() :]).strip()
        return now_local.date() + timedelta(days=delta), working

    return None, working


def _extract_time(text: str) -> tuple[Optional[time], str]:
    """Extract a clock time (e.g. 'at 9 PM', 'at 14:30') and return (time_or_none, remaining_text)."""
    working = text
    ampm = re.search(
        r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",
        working,
        flags=re.IGNORECASE,
    )
    if ampm:
        hour = int(ampm.group(1))
        minute = int(ampm.group(2) or 0)
        meridiem = ampm.group(3).lower()
        if 1 <= hour <= 12 and 0 <= minute <= 59:
            if meridiem == "pm" and hour != 12:
                hour += 12
            elif meridiem == "am" and hour == 12:
                hour = 0
            working = (working[: ampm.start()] + " " + working[ampm.end() :]).strip()
            return time(hour=hour, minute=minute), working

    hhmm = re.search(r"\bat\s+(\d{1,2}):(\d{2})\b", working, flags=re.IGNORECASE)
    if hhmm:
        hour = int(hhmm.group(1))
        minute = int(hhmm.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            working = (working[: hhmm.start()] + " " + working[hhmm.end() :]).strip()
            return time(hour=hour, minute=minute), working

    named = [
        (r"\b(?:this\s+)?morning\b", time(9, 0)),
        (r"\b(?:this\s+)?afternoon\b", time(14, 0)),
        (r"\b(?:this\s+)?evening\b", time(19, 0)),
        (r"\btonight\b", time(20, 0)),
    ]
    for pattern, t_val in named:
        m = re.search(pattern, working, flags=re.IGNORECASE)
        if m:
            working = (working[: m.start()] + " " + working[m.end() :]).strip()
            return t_val, working

    return None, working


def _extract_priority(text: str) -> tuple[str, str]:
    working = text
    if re.search(r"\b(high\s+priority|urgent|asap|critical|high)\b", working, flags=re.IGNORECASE):
        working = re.sub(
            r"\b(with\s+)?(a\s+)?(high\s+priority|priority\s+high|urgent|asap)\b",
            "",
            working,
            flags=re.IGNORECASE,
        ).strip()
        return "high", working
    if re.search(r"\b(low\s+priority|minor|whenever)\b", working, flags=re.IGNORECASE):
        working = re.sub(
            r"\b(with\s+)?(a\s+)?(low\s+priority|priority\s+low|minor)\b",
            "",
            working,
            flags=re.IGNORECASE,
        ).strip()
        return "low", working
    return "medium", working


def _extract_recurrence(text: str) -> tuple[str, int, str]:
    working = text
    custom = re.search(r"\bevery\s+(\d+)\s+days?\b", working, flags=re.IGNORECASE)
    if custom:
        interval = int(custom.group(1))
        if 1 <= interval <= 365:
            working = (working[: custom.start()] + " " + working[custom.end() :]).strip()
            return "custom", interval, working
    weekly_day = re.search(
        r"\bevery\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        working,
        flags=re.IGNORECASE,
    )
    if weekly_day:
        working = (
            working[: weekly_day.start()]
            + " "
            + weekly_day.group(1)
            + " "
            + working[weekly_day.end() :]
        ).strip()
        return "weekly", 1, working
    if re.search(r"\b(every\s+week|weekly)\b", working, flags=re.IGNORECASE):
        working = re.sub(r"\b(every\s+week|weekly)\b", "", working, flags=re.IGNORECASE).strip()
        return "weekly", 1, working
    if re.search(r"\b(every\s+day|daily)\b", working, flags=re.IGNORECASE):
        working = re.sub(r"\b(every\s+day|daily)\b", "", working, flags=re.IGNORECASE).strip()
        return "daily", 1, working
    return "none", 1, working


def _clean_title(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" \t\r\n.,:;!?-\"'")
    cleaned = re.sub(r"^(to|that|for|called|named)\s+", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned[:200]


def _run_tool(
    db: Session,
    user_id: int,
    tz_offset_minutes: int,
    tool_logs: list[ToolExecutionLog],
    tool_name: str,
    args: dict[str, Any],
    timezone_name: str = "UTC",
) -> tuple[bool, dict[str, Any]]:
    parsed_args, ok, result_payload = execute_tool_call(
        db=db,
        user_id=user_id,
        tool_name=tool_name,
        raw_arguments=json.dumps(args),
        tz_offset_minutes=tz_offset_minutes,
        timezone_name=timezone_name,
    )
    tool_logs.append(
        ToolExecutionLog(
            tool_name=tool_name,
            arguments=parsed_args,
            success=ok,
            result=result_payload,
        )
    )
    return ok, result_payload


def _lookup_wikipedia_summary(query: str) -> Optional[tuple[str, str]]:
    """Fetch a concise factual summary from Wikipedia's free public REST API."""
    topic = re.sub(
        r"^(what\s+is|who\s+is|tell\s+me\s+about|explain|define)\s+",
        "",
        query.strip(),
        flags=re.IGNORECASE,
    )
    topic = re.sub(r"\b(simply|briefly|in\s+simple\s+terms|please)\b", "", topic, flags=re.IGNORECASE)
    topic = topic.strip(" ?.!")
    if not topic or len(topic) > 100:
        return None
    slug = urllib.parse.quote(topic.replace(" ", "_"))
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
    req = urllib.request.Request(url, headers={"User-Agent": "SmartAIAssistant/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=4) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))
            extract = (data.get("extract") or "").strip()
            title = (data.get("title") or topic).strip()
            if extract:
                return title, extract
    except Exception:
        return None
    return None


def _handle_reminder_create(
    db: Session,
    user: User,
    message: str,
    now_local: datetime,
    tz_offset_minutes: int,
    tool_logs: list[ToolExecutionLog],
    timezone_name: str = "UTC",
) -> str:
    working = re.sub(
        r"^(please\s+)?(remind\s+me(\s+to)?|set\s+(?:(?:a|the)\s+)?reminder(\s+to|\s+for)?|create\s+(?:(?:a|the)\s+)?reminder(\s+to|\s+for)?|add\s+(?:(?:a|the)\s+)?reminder(\s+to|\s+for)?|schedule\s+(?:(?:a|the)\s+)?reminder(\s+to|\s+for)?|reminder\s+(?:at|for|to)\s*)\s*",
        "",
        message,
        flags=re.IGNORECASE,
    ).strip()

    # Handle relative durations like "in 30 minutes" or "in 2 hours"
    recurrence_rule, recurrence_interval_days, working = _extract_recurrence(working)
    remind_dt: Optional[datetime] = None
    rel_match = re.search(r"\bin\s+(\d+)\s+(minute|minutes|min|mins|hour|hours|hr|hrs)\b", working, flags=re.IGNORECASE)
    if rel_match:
        amount = int(rel_match.group(1))
        unit = rel_match.group(2).lower()
        delta = timedelta(hours=amount) if unit.startswith(("hour", "hr")) else timedelta(minutes=amount)
        remind_dt = now_local + delta
        working = (working[: rel_match.start()] + " " + working[rel_match.end() :]).strip()
    else:
        parsed_time, working = _extract_time(working)
        parsed_date, working = _extract_date(working, now_local)
        if parsed_date and parsed_time:
            remind_dt = datetime.combine(parsed_date, parsed_time)
        elif parsed_time:
            candidate = datetime.combine(now_local.date(), parsed_time)
            if candidate <= now_local:
                candidate += timedelta(days=1)
            remind_dt = candidate
        elif parsed_date:
            remind_dt = datetime.combine(parsed_date, time(9, 0))
        else:
            if recurrence_rule != "none":
                remind_dt = datetime.combine(now_local.date(), time(9, 0))
                if remind_dt <= now_local:
                    remind_dt += timedelta(days=1)
            else:
                remind_dt = now_local + timedelta(hours=1)

    working = re.sub(r"^(?:title|name)\s*[:=-]?\s*", "", working, flags=re.IGNORECASE).strip()
    title = _clean_title(working) or "Reminder"
    remind_iso = remind_dt.strftime("%Y-%m-%dT%H:%M:%S")
    ok, res = _run_tool(
        db,
        user.id,
        tz_offset_minutes,
        tool_logs,
        "create_reminder",
        {
            "title": title,
            "remind_at": remind_iso,
            "recurrence_rule": recurrence_rule,
            "recurrence_interval_days": recurrence_interval_days,
            "timezone_name": timezone_name,
        },
        timezone_name,
    )
    if not ok:
        return f"I could not create that reminder: {res.get('error', 'Unknown error')}."

    rem = res["reminder"]
    pretty_time = remind_dt.strftime("%b %d, %Y at %I:%M %p").replace(" 0", " ")
    recurrence_label = {
        "daily": " (repeats daily)",
        "weekly": " (repeats weekly)",
        "custom": f" (repeats every {recurrence_interval_days} days)",
    }.get(recurrence_rule, "")
    return (
        f"Reminder scheduled:\n"
        f"- **{rem['title']}** (ID #{rem['id']})\n"
        f"- **When:** {pretty_time}{recurrence_label}"
    )


def _handle_task_create(
    db: Session,
    user: User,
    message: str,
    now_local: datetime,
    tz_offset_minutes: int,
    tool_logs: list[ToolExecutionLog],
    timezone_name: str = "UTC",
) -> str:
    priority, message_without_priority = _extract_priority(message)
    working = re.sub(
        r"^(please\s+)?(add|create|new|make|schedule)\s+(?:a\s+)?(?:new\s+)?(?:high\s+priority\s+|low\s+priority\s+|medium\s+priority\s+)?(?:task|to-?do)\s*(?:to|for|called|named|:)?\s*",
        "",
        message_without_priority,
        flags=re.IGNORECASE,
    ).strip()
    if working == message.strip():
        working = re.sub(
            r"^(?:i\s+(?:need|have|got|gotta|should|must)\s+to|"
            r"(?:need|have|gotta)\s+to|i(?:'m| am)\s+supposed\s+to|"
            r"please\s+remember\s+to|remember\s+to|don't\s+forget\s+to|todo:?)\s*",
            "",
            working,
            flags=re.IGNORECASE,
        ).strip()

    parsed_date, working = _extract_date(working, now_local)
    parsed_time, working = _extract_time(working)
    due_dt = None
    if parsed_date and parsed_time:
        due_dt = datetime.combine(parsed_date, parsed_time)
    elif parsed_time:
        due_dt = datetime.combine(now_local.date(), parsed_time)
        if due_dt <= now_local:
            due_dt += timedelta(days=1)
    category_match = re.search(r"\bcategory\s+([a-z][a-z0-9 -]{0,78})$", working, flags=re.IGNORECASE)
    category = None
    if category_match:
        category = category_match.group(1).strip()
        working = working[: category_match.start()].strip()
    title = _clean_title(working)
    if not title:
        return "What should the task title be? For example: *\"Add a task to finish my report tomorrow\"*."

    args: dict[str, Any] = {"title": title, "priority": priority}
    if category:
        args["category"] = category
    if due_dt:
        args["due_date"] = due_dt.isoformat()
    elif parsed_date:
        args["due_date"] = parsed_date.isoformat()

    ok, res = _run_tool(db, user.id, tz_offset_minutes, tool_logs, "add_task", args, timezone_name)
    if not ok:
        return f"I could not add that task: {res.get('error', 'Unknown error')}."

    task = res["task"]
    due_line = f"\n- **Due:** {(due_dt or parsed_date).isoformat()}" if parsed_date or due_dt else ""
    return (
        f"Added task to your list:\n"
        f"- **{task['title']}** (ID #{task['id']})\n"
        f"- **Priority:** {task['priority'].capitalize()}{due_line}"
    )


def _find_matching_task(
    db: Session,
    user: User,
    query: str,
    tz_offset_minutes: int,
    tool_logs: list[ToolExecutionLog],
    status_filter: str = "all",
) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    _, list_res = _run_tool(
        db,
        user.id,
        tz_offset_minutes,
        tool_logs,
        "get_tasks",
        {"status": status_filter},
    )
    tasks = list_res.get("tasks", [])
    q = _clean_title(query).lower()
    exact = [t for t in tasks if t["title"].lower() == q]
    if len(exact) == 1:
        return exact[0], None
    partial = [t for t in tasks if q and (q in t["title"].lower() or t["title"].lower() in q)]
    if len(partial) == 1:
        return partial[0], None
    if len(partial) > 1:
        options = "\n".join(f"- **#{t['id']}**: {t['title']} ({t['status']})" for t in partial[:5])
        return None, f"I found multiple matching tasks. Please specify the task ID:\n{options}"
    return None, f"I could not find a task matching **{query}**."


def _format_daily_schedule_response(
    db: Session,
    user: User,
    target_d: date,
    tz_offset_minutes: int,
    tool_logs: list[ToolExecutionLog],
) -> str:
    ok, res = _run_tool(
        db,
        user.id,
        tz_offset_minutes,
        tool_logs,
        "get_daily_schedule",
        {"date": target_d.isoformat()},
    )
    if not ok:
        return f"Could not load schedule: {res.get('error', 'Unknown error')}."

    due_tasks = res.get("tasks_due", [])
    overdue = res.get("overdue_tasks", [])
    unscheduled = res.get("unscheduled_tasks", [])
    reminders = res.get("reminders", [])
    upcoming = res.get("upcoming_tasks", [])

    open_today = [task for task in due_tasks if task["status"] != "completed"]
    lines = [
        "Good morning! Here is your SHARQI daily briefing.",
        f"You have {len(open_today)} pending task(s) due today.",
    ]
    if overdue:
        lines.append("\n**Overdue Tasks (Tackle First):**")
        for t in sorted(
            overdue,
            key=lambda task: (
                {"high": 0, "medium": 1, "low": 2}.get(task["priority"], 3),
                task.get("due_date_local") or "",
            ),
        ):
            lines.append(f"- **#{t['id']} {t['title']}** ({t['priority']} priority)")
    if due_tasks:
        lines.append("\n**Tasks Due:**")
        overdue_ids = {task["id"] for task in overdue}
        for t in sorted(
            due_tasks,
            key=lambda task: (
                {"high": 0, "medium": 1, "low": 2}.get(task["priority"], 3),
                task.get("due_date_local") or "",
            ),
        ):
            if t["id"] in overdue_ids:
                continue
            mark = "Completed" if t["status"] == "completed" else t["priority"].capitalize()
            lines.append(f"- **#{t['id']} {t['title']}** — {mark}")
    if upcoming:
        lines.append("\n**Upcoming Deadlines (Next 7 Days):**")
        for task in upcoming:
            lines.append(
                f"- **#{task['id']} {task['title']}** — {task['priority']} priority, due `{task['due_date_local']}`"
            )
    if reminders:
        lines.append("\n**Reminders:**")
        for r in reminders:
            lines.append(f"- **#{r['id']} {r['title']}** at `{r['remind_at_local']}` ({r['status']})")
    if unscheduled:
        lines.append("\n**Suggested Focus Tasks (Unscheduled):**")
        for t in unscheduled[:5]:
            lines.append(f"- **#{t['id']} {t['title']}** ({t['priority']} priority)")
    if not (overdue or due_tasks or reminders or unscheduled or upcoming):
        lines.append(
            "\nYou have no pending tasks or reminders for this day yet. "
            "Try saying *\"Add a task to study Python tomorrow\"* or *\"Remind me to review notes at 9 PM\"*."
        )
    most_urgent = next(
        (task for task in overdue if task.get("priority") == "high"),
        None,
    ) or next((task for task in overdue), None) or next(
        (
            task
            for task in sorted(
                open_today,
                key=lambda item: (
                    {"high": 0, "medium": 1, "low": 2}.get(item["priority"], 3),
                    item.get("due_date_local") or "",
                ),
            )
        ),
        None,
    )
    if most_urgent:
        lines.append(f"\nYour most urgent task is **{most_urgent['title']}**.")
        lines.append("Would you like help planning your day?")
    return "\n".join(lines)


def run_local_chat_turn(
    db: Session,
    user: User,
    user_message: str,
    tz_offset_minutes: int = 0,
    local_time_iso: Optional[str] = None,
    timezone_name: str = "UTC",
    history_messages: Optional[list[dict[str, str]]] = None,
) -> tuple[str, list[ToolExecutionLog], str]:
    """Execute natural-language commands directly against the user's real SQLite tools."""
    now_local = _current_local_dt(tz_offset_minutes, local_time_iso)
    text = user_message.strip()
    lower = text.lower()
    tool_logs: list[ToolExecutionLog] = []
    model_name = "smart-local-agent"
    prior_assistant = next(
        (
            message.get("content", "")
            for message in reversed(history_messages or [])
            if message.get("role") == "assistant"
        ),
        "",
    )
    awaiting_completion = "would you like me to mark it completed" in prior_assistant.lower()
    if awaiting_completion and re.fullmatch(
        r"\s*(yes|yeah|yep|yes,? completed|yes,? done|i completed it)\.?!?\s*",
        lower,
    ):
        id_match = re.search(r"#(\d+)\b", prior_assistant)
        if id_match:
            task_id = int(id_match.group(1))
            ok, result = _run_tool(
                db,
                user.id,
                tz_offset_minutes,
                tool_logs,
                "complete_task",
                {"task_id": task_id},
                timezone_name,
            )
            if ok:
                return f"Confirmed — **{result['task']['title']}** is now marked completed.", tool_logs, model_name
            return f"I could not update that task: {result.get('error', 'Unknown error')}.", tool_logs, model_name
    if awaiting_completion and re.search(r"\b(not yet|no|haven't|have not)\b", lower):
        return "Understood. I’ve left the task pending. Would you like me to set another reminder?", tool_logs, model_name

    # 1. Greetings / Help
    if re.fullmatch(r"(hi|hello|hey|hi sharqi|hello sharqi|good morning|good afternoon|good evening)[!. ]*", lower) or re.search(
        r"\bwhat can you (do|help)\b|\bhelp me\b|\byour capabilities\b", lower
    ):
        return (
            f"Hello {user.name}! I'm **SHARQI**, your personal assistant, running in built-in local mode (no API key needed).\n\n"
            "Tell me naturally what you want done:\n"
            "- **Tasks:** *\"Add a high priority task to complete my AI assignment tomorrow\"*, *\"What tasks do I have pending?\"*, *\"Complete task #1\"*\n"
            "- **Reminders:** *\"Remind me to study Python at 9 PM\"*, *\"Show my reminders\"*\n"
            "- **Schedule:** *\"Give me a productive schedule for today\"*, *\"What's on my schedule tomorrow?\"*",
            tool_logs,
            model_name,
        )

    # 2. Schedule / Plan day
    if re.search(
        r"\b(schedule|plan\s+my\s+day|agenda|today'?s\s+plan|daily\s+plan|what\s+should\s+i\s+do\s+today|what\s+tasks?\s+should\s+i\s+(?:complete|do)\s+today|daily\s+report|daily\s+briefing)\b",
        lower,
    ):
        parsed_date, _ = _extract_date(text, now_local)
        target_d = parsed_date or now_local.date()
        reply = _format_daily_schedule_response(db, user, target_d, tz_offset_minutes, tool_logs)
        return reply, tool_logs, model_name

    if re.search(r"\b(have you completed|did you complete|is .* completed|is .* done)\b", lower):
        query = re.sub(
            r"\b(have you completed|did you complete|is|my|the|task|completed|done|yet)\b",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip(" ?.")
        match, err_msg = _find_matching_task(
            db, user, query, tz_offset_minutes, tool_logs, status_filter="all"
        )
        if err_msg:
            return err_msg, tool_logs, model_name
        if match["status"] == "completed":
            return f"Yes — **{match['title']}** is already marked completed.", tool_logs, model_name
        return (
            f"**{match['title']}** (task #{match['id']}) is still pending. "
            "Would you like me to mark it completed if you’ve finished?",
            tool_logs,
            model_name,
        )

    if re.search(r"\b(reschedule|change|move|update)\b", lower) and re.search(
        r"\b(deadline|due|task|assignment)\b", lower
    ):
        parsed_date, remaining = _extract_date(text, now_local)
        parsed_time, remaining = _extract_time(remaining)
        due_dt = None
        if parsed_date and parsed_time:
            due_dt = datetime.combine(parsed_date, parsed_time)
        elif parsed_time:
            due_dt = datetime.combine(now_local.date(), parsed_time)
            if due_dt <= now_local:
                due_dt += timedelta(days=1)
        elif parsed_date:
            due_dt = datetime.combine(parsed_date, time(18, 0))
        if due_dt is None:
            return "What date and time should I move that task to?", tool_logs, model_name
        task_id_match = re.search(r"#(\d+)\b", text)
        query = re.sub(
            r"\b(please|reschedule|change|move|update|the|my|task|assignment|deadline|due|date|to|on|by|of)\b|#?\d+",
            "",
            remaining,
            flags=re.IGNORECASE,
        ).strip(" ?.")
        if task_id_match:
            query = ""
            _, task_list = _run_tool(
                db, user.id, tz_offset_minutes, tool_logs, "get_tasks", {"status": "all"}, timezone_name
            )
            match = next(
                (task for task in task_list.get("tasks", []) if task["id"] == int(task_id_match.group(1))),
                None,
            )
            err_msg = None if match else f"I could not find task #{task_id_match.group(1)}."
        else:
            match, err_msg = _find_matching_task(
                db, user, query, tz_offset_minutes, tool_logs, status_filter="all"
            )
        if err_msg:
            return err_msg, tool_logs, model_name
        ok, result = _run_tool(
            db,
            user.id,
            tz_offset_minutes,
            tool_logs,
            "update_task",
            {"task_id": match["id"], "due_date": due_dt.isoformat()},
            timezone_name,
        )
        if ok:
            return f"Rescheduled **{result['task']['title']}** to {due_dt.strftime('%b %d at %I:%M %p')}.", tool_logs, model_name
        return f"I could not reschedule that task: {result.get('error', 'Unknown error')}.", tool_logs, model_name

    # 3. Reminders: list / delete / create
    if re.search(r"\breminders?\b", lower) and re.search(r"\b(show|list|get|what|pending|upcoming|my)\b", lower) and not re.search(
        r"\b(create|add|set|new|delete|remove|cancel)\b", lower
    ):
        status_arg = "pending" if "pending" in lower else "delivered" if "delivered" in lower else "all"
        _, res = _run_tool(db, user.id, tz_offset_minutes, tool_logs, "get_reminders", {"status": status_arg})
        items = res.get("reminders", [])
        if not items:
            return "You have no reminders yet. Say *\"Remind me to study Python at 9 PM\"* to set one.", tool_logs, model_name
        rows = "\n".join(f"- **#{r['id']} {r['title']}** — `{r['remind_at']}` ({r['status']})" for r in items)
        return f"Here are your reminders ({len(items)}):\n{rows}", tool_logs, model_name

    if re.search(r"\b(delete|remove|cancel)\b", lower) and "reminder" in lower:
        id_match = re.search(r"#?(\d+)\b", lower)
        if id_match:
            rid = int(id_match.group(1))
            ok, res = _run_tool(db, user.id, tz_offset_minutes, tool_logs, "delete_reminder", {"reminder_id": rid})
            return (
                f"Deleted reminder **#{rid}**." if ok else f"Could not delete reminder #{rid}: {res.get('error', '')}",
                tool_logs,
                model_name,
            )
        _, list_res = _run_tool(db, user.id, tz_offset_minutes, tool_logs, "get_reminders", {"status": "all"})
        query = re.sub(r"\b(delete|remove|cancel|the|my|reminder)\b", "", text, flags=re.IGNORECASE).strip()
        matches = [r for r in list_res.get("reminders", []) if query and query.lower() in r["title"].lower()]
        if len(matches) == 1:
            rid = matches[0]["id"]
            ok, _ = _run_tool(db, user.id, tz_offset_minutes, tool_logs, "delete_reminder", {"reminder_id": rid})
            return (f"Deleted reminder **#{rid} ({matches[0]['title']})**." if ok else "Could not delete reminder."), tool_logs, model_name
        return "Please specify which reminder ID to delete (for example: *\"Delete reminder #1\"*).", tool_logs, model_name

    if re.search(
        r"\bremind\s+me\b"
        r"|\b(set|create|add|schedule)\s+(?:(?:a|the)\s+)?reminder\b"
        r"|\breminder\s+(?:at|for|to)\b",
        lower,
    ):
        reply = _handle_reminder_create(
            db, user, text, now_local, tz_offset_minutes, tool_logs, timezone_name
        )
        return reply, tool_logs, model_name

    # 4. Add task (check before 'complete'/'delete' so titles like "task to complete X" route to add_task)
    if re.search(
        r"^(please\s+)?((add|create|new|make)\s+(?:a\s+)?(?:new\s+)?(?:(?:high|low|medium)\s+priority\s+)?(?:task|to-?do)\b|"
        r"i\s+(?:need|have|got|gotta|should|must)\s+to\b|"
        r"(?:need|have|gotta)\s+to\b|i(?:'m| am)\s+supposed\s+to\b|"
        r"please\s+remember\s+to\b|remember\s+to\b|don't\s+forget\s+to\b|todo:)",
        lower,
    ):
        reply = _handle_task_create(
            db, user, text, now_local, tz_offset_minutes, tool_logs, timezone_name
        )
        return reply, tool_logs, model_name

    # 5. Complete task
    if re.search(
        r"^(please\s+)?(complete|finish|finished|i\s+finished|done\s+with|mark\b.*\b(done|complete|completed))",
        lower,
    ):
        id_match = re.search(r"#?(\d+)\b", lower)
        if id_match:
            tid = int(id_match.group(1))
            ok, res = _run_tool(db, user.id, tz_offset_minutes, tool_logs, "complete_task", {"task_id": tid})
            if ok:
                return f"Marked task **#{tid} ({res['task']['title']})** as completed!", tool_logs, model_name
            return f"Could not complete task #{tid}: {res.get('error', 'Not found')}.", tool_logs, model_name
        query = re.sub(
            r"\b(please|complete|finish|finished|mark|as|done|completed|the|my|task)\b",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip()
        match, err_msg = _find_matching_task(db, user, query, tz_offset_minutes, tool_logs, status_filter="pending")
        if err_msg:
            return err_msg, tool_logs, model_name
        ok, res = _run_tool(db, user.id, tz_offset_minutes, tool_logs, "complete_task", {"task_id": match["id"]})
        if ok:
            return f"Marked task **#{match['id']} ({res['task']['title']})** as completed!", tool_logs, model_name
        return f"Could not complete task: {res.get('error', 'Unknown error')}.", tool_logs, model_name

    # 6. Delete task
    if re.search(r"^(please\s+)?(delete|remove)\b", lower) and (
        "task" in lower or re.search(r"#\d+", lower)
    ):
        id_match = re.search(r"#?(\d+)\b", lower)
        if id_match:
            tid = int(id_match.group(1))
            ok, res = _run_tool(db, user.id, tz_offset_minutes, tool_logs, "delete_task", {"task_id": tid})
            return (
                f"Deleted task **#{tid}**." if ok else f"Could not delete task #{tid}: {res.get('error', '')}",
                tool_logs,
                model_name,
            )
        if re.search(r"\b(last|old|most recent|newest|oldest)\s+task\b", lower):
            _, list_res = _run_tool(
                db,
                user.id,
                tz_offset_minutes,
                tool_logs,
                "get_tasks",
                {"status": "all"},
                timezone_name,
            )
            tasks = list_res.get("tasks", [])
            if tasks:
                task = tasks[-1] if re.search(r"\b(old|oldest)\b", lower) else tasks[0]
                ok, result = _run_tool(
                    db,
                    user.id,
                    tz_offset_minutes,
                    tool_logs,
                    "delete_task",
                    {"task_id": task["id"]},
                    timezone_name,
                )
                if ok:
                    return f"Deleted **{task['title']}** (task #{task['id']}).", tool_logs, model_name
                return f"I could not delete that task: {result.get('error', 'Unknown error')}.", tool_logs, model_name
            return "There are no tasks to delete.", tool_logs, model_name
        query = re.sub(r"\b(please|delete|remove|the|my|task)\b", "", text, flags=re.IGNORECASE).strip()
        match, err_msg = _find_matching_task(db, user, query, tz_offset_minutes, tool_logs, status_filter="all")
        if err_msg:
            return err_msg, tool_logs, model_name
        ok, _ = _run_tool(db, user.id, tz_offset_minutes, tool_logs, "delete_task", {"task_id": match["id"]})
        return (
            f"Deleted task **#{match['id']} ({match['title']})**." if ok else "Could not delete task.",
            tool_logs,
            model_name,
        )

    # 7. List tasks
    if (
        re.search(r"\b(tasks?|to-?dos?)\b", lower)
        or re.search(r"\b(overdue|what have i completed|most important|next important)\b", lower)
    ) and re.search(
        r"\b(what|show|list|get|pending|completed|in_progress|all|my|have|overdue|important)\b",
        lower,
    ) and not re.search(r"\b(add|create|new|make)\b", lower):
        status_arg = (
            "completed"
            if "completed" in lower or "done" in lower
            else "overdue"
            if "overdue" in lower
            else "pending"
            if "pending" in lower or "open" in lower or "left" in lower
            else "all"
        )
        priority_arg = (
            "high"
            if re.search(r"\b(high|important|urgent)\b", lower)
            else "low"
            if "low" in lower
            else "medium"
            if "medium" in lower
            else "all"
        )
        _, res = _run_tool(
            db,
            user.id,
            tz_offset_minutes,
            tool_logs,
            "get_tasks",
            {"status": status_arg, "priority": priority_arg},
            timezone_name,
        )
        tasks = res.get("tasks", [])
        if not tasks:
            return "You have no matching tasks right now. Try *\"Add a task to complete my AI assignment tomorrow\"*.", tool_logs, model_name
        rows = "\n".join(
            f"- **#{t['id']} {t['title']}** — {t['priority']} priority • {t['status']}"
            + (f" • due `{t['due_date']}`" if t.get("due_date") else "")
            for t in tasks
        )
        return f"Here are your tasks ({len(tasks)}):\n{rows}", tool_logs, model_name

    # 8. General knowledge lookup (free public Wikipedia summary) + honest guidance
    if re.match(r"^(what\s+is|who\s+is|explain|define|tell\s+me\s+about)\b", lower):
        wiki = _lookup_wikipedia_summary(text)
        if wiki:
            title, extract = wiki
            return f"**{title}**\n\n{extract}", tool_logs, model_name

    return (
        "I didn’t catch what you want me to do. Please repeat the task or reminder.",
        tool_logs,
        model_name,
    )


def generate_local_daily_plan(
    db: Session,
    user: User,
    target_date_str: str,
    tz_offset_minutes: int = 0,
    timezone_name: Optional[str] = None,
) -> PlanDayResponse:
    """Build a prioritized time-blocked daily schedule from the user's real SQLite tasks and reminders."""
    target_d = date.fromisoformat(target_date_str)
    sched = schedule_service.get_daily_schedule(
        db=db,
        user_id=user.id,
        target_date=target_d,
        tz_offset_minutes=tz_offset_minutes,
        timezone_name=timezone_name,
    )

    def fmt_time(dt: Optional[datetime]) -> str:
        if not dt:
            return ""
        if timezone_name:
            return dt.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(timezone_name)).strftime("%H:%M")
        return (dt - timedelta(minutes=tz_offset_minutes)).strftime("%H:%M")

    blocks: list[ScheduleBlock] = []
    priority_rank = {"high": 0, "medium": 1, "low": 2}

    overdue = sorted(sched["overdue_tasks"], key=lambda t: priority_rank.get(t.priority, 1))
    due_pending = sorted(
        [t for t in sched["tasks"] if t.status != "completed"],
        key=lambda t: priority_rank.get(t.priority, 1),
    )
    unscheduled = sorted(sched["unscheduled_tasks"], key=lambda t: priority_rank.get(t.priority, 1))
    reminders = sched["reminders"]

    hour_cursor = 9
    for task in overdue[:2]:
        blocks.append(
            ScheduleBlock(
                time=f"{hour_cursor:02d}:00 - {hour_cursor + 1:02d}:00",
                title=f"Catch up: {task.title}",
                category="Task",
                priority=task.priority,
                notes="Overdue task prioritized first.",
            )
        )
        hour_cursor += 1

    for task in due_pending[:3]:
        blocks.append(
            ScheduleBlock(
                time=f"{hour_cursor:02d}:00 - {hour_cursor + 1:02d}:00",
                title=task.title,
                category="Deep Work" if task.priority == "high" else "Task",
                priority=task.priority,
                notes="Due on this date.",
            )
        )
        hour_cursor += 1

    for rem in reminders:
        t_str = fmt_time(rem.remind_at) or f"{hour_cursor:02d}:00"
        blocks.append(
            ScheduleBlock(
                time=t_str,
                title=rem.title,
                category="Reminder",
                priority="medium",
                notes="Scheduled reminder.",
            )
        )

    if blocks:
        blocks.append(
            ScheduleBlock(
                time=f"{min(hour_cursor, 16):02d}:00 - {min(hour_cursor, 16):02d}:20",
                title="Short recharge break",
                category="Break",
                priority="low",
                notes="Step away and hydrate.",
            )
        )
        hour_cursor += 1

    for task in unscheduled[:2]:
        if hour_cursor >= 18:
            break
        blocks.append(
            ScheduleBlock(
                time=f"{hour_cursor:02d}:00 - {hour_cursor + 1:02d}:00",
                title=task.title,
                category="Task",
                priority=task.priority,
                notes="Unscheduled pending task.",
            )
        )
        hour_cursor += 1

    if not blocks:
        blocks = [
            ScheduleBlock(
                time="09:00 - 10:00",
                title="Morning planning & inbox review",
                category="Planning",
                priority="medium",
                notes="No tasks due yet — add tasks to customize this block.",
            ),
            ScheduleBlock(
                time="10:15 - 11:45",
                title="Deep work focus session",
                category="Deep Work",
                priority="high",
                notes="Tackle your most important priority.",
            ),
            ScheduleBlock(
                time="14:00 - 15:00",
                title="Progress check & task wrap-up",
                category="Planning",
                priority="low",
                notes="Review completed work and set tomorrow's priorities.",
            ),
        ]

    total_items = len(overdue) + len(due_pending) + len(reminders)
    summary = (
        f"Organized {total_items} due/overdue items and {len(unscheduled)} pending tasks for {target_date_str}."
        if total_items or unscheduled
        else f"Balanced focus template for {target_date_str} (no tasks due yet)."
    )
    return PlanDayResponse(
        date=target_date_str,
        summary=summary,
        blocks=blocks,
        model_used="smart-local-agent",
    )
