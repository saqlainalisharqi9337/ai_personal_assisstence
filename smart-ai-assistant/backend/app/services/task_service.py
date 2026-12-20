"""Task business logic enforcing strict user ownership."""

from datetime import datetime
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy import asc, case, desc, or_
from sqlalchemy.orm import Session

from app.models.task import Task
from app.utils.time_utils import ensure_utc_naive, utcnow_naive

VALID_PRIORITIES = {"low", "medium", "high"}
VALID_STATUSES = {"pending", "in_progress", "completed"}


def list_tasks(
    db: Session,
    user_id: int,
    status_filter: Optional[str] = None,
    priority_filter: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
) -> list[Task]:
    """Return tasks belonging to user_id with optional filtering and sorting."""
    query = db.query(Task).filter(Task.user_id == user_id)

    if status_filter and status_filter != "all":
        if status_filter == "overdue":
            now = utcnow_naive()
            query = query.filter(
                Task.status != "completed",
                Task.due_date.is_not(None),
                Task.due_date < now,
            )
        elif status_filter not in VALID_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status filter: {status_filter}",
            )
        if status_filter != "overdue":
            query = query.filter(Task.status == status_filter)

    if priority_filter and priority_filter != "all":
        if priority_filter not in VALID_PRIORITIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid priority filter: {priority_filter}",
            )
        query = query.filter(Task.priority == priority_filter)

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(Task.title.ilike(term), Task.description.ilike(term))
        )

    direction = asc if sort_dir == "asc" else desc

    if sort_by == "priority":
        priority_rank = case(
            (Task.priority == "high", 3),
            (Task.priority == "medium", 2),
            else_=1,
        )
        query = query.order_by(direction(priority_rank), Task.created_at.desc())
    elif sort_by == "due_date":
        # Keep null due dates at the end when sorting ascending
        nulls_last = case((Task.due_date.is_(None), 1), else_=0)
        query = query.order_by(nulls_last.asc(), direction(Task.due_date), Task.created_at.desc())
    elif sort_by == "title":
        query = query.order_by(direction(Task.title))
    elif sort_by == "status":
        query = query.order_by(direction(Task.status), Task.created_at.desc())
    else:
        query = query.order_by(direction(Task.created_at))

    return query.all()


def get_task_for_user(db: Session, user_id: int, task_id: int) -> Task:
    """Fetch a single task owned by user_id or raise 404."""
    task = db.query(Task).filter(Task.id == task_id, Task.user_id == user_id).first()
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task #{task_id} not found.",
        )
    return task


def create_task(
    db: Session,
    user_id: int,
    title: str,
    description: Optional[str] = None,
    category: Optional[str] = None,
    priority: str = "medium",
    status_val: str = "pending",
    due_date: Optional[datetime] = None,
) -> Task:
    """Create a task for the given user."""
    if priority not in VALID_PRIORITIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Priority must be one of: low, medium, high.",
        )
    if status_val not in VALID_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Status must be one of: pending, in_progress, completed.",
        )

    now = utcnow_naive()
    normalized_due = ensure_utc_naive(due_date) if due_date else None
    task = Task(
        user_id=user_id,
        title=title.strip(),
        description=description.strip() if description else None,
        category=category.strip() if category else None,
        priority=priority,
        status=status_val,
        due_date=normalized_due,
        completed_at=now if status_val == "completed" else None,
        created_at=now,
        updated_at=now,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def update_task(
    db: Session,
    user_id: int,
    task_id: int,
    title: Optional[str] = None,
    description: Optional[str] = None,
    category: Optional[str] = None,
    clear_category: bool = False,
    priority: Optional[str] = None,
    status_val: Optional[str] = None,
    due_date: Optional[datetime] = None,
    clear_due_date: bool = False,
) -> Task:
    """Update fields on a user-owned task."""
    task = get_task_for_user(db, user_id, task_id)

    if title is not None:
        task.title = title.strip()
    if description is not None:
        task.description = description.strip() or None
    if clear_category:
        task.category = None
    elif category is not None:
        task.category = category.strip() or None
    if priority is not None:
        if priority not in VALID_PRIORITIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Priority must be one of: low, medium, high.",
            )
        task.priority = priority
    if clear_due_date:
        task.due_date = None
        task.notified_at = None
    elif due_date is not None:
        task.due_date = ensure_utc_naive(due_date)
        task.notified_at = None

    if status_val is not None:
        if status_val not in VALID_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Status must be one of: pending, in_progress, completed.",
            )
        if status_val == "completed" and task.status != "completed":
            task.completed_at = utcnow_naive()
        elif status_val != "completed":
            task.completed_at = None
        task.status = status_val

    task.updated_at = utcnow_naive()
    db.commit()
    db.refresh(task)
    return task


def complete_task(db: Session, user_id: int, task_id: int) -> Task:
    """Mark a task completed."""
    return update_task(db, user_id, task_id, status_val="completed")


def delete_task(db: Session, user_id: int, task_id: int) -> dict:
    """Delete a user-owned task."""
    task = get_task_for_user(db, user_id, task_id)
    title = task.title
    db.delete(task)
    db.commit()
    return {"id": task_id, "title": title, "deleted": True}
