"""Task CRUD endpoints."""

from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.task import TaskCreate, TaskResponse, TaskUpdate
from app.services import task_service
from app.utils.rate_limit import limit_general
from app.utils.security import get_current_user

router = APIRouter(
    prefix="/api/tasks",
    tags=["Tasks"],
    dependencies=[Depends(limit_general)],
)


@router.get("", response_model=list[TaskResponse])
def get_tasks(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    priority: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List tasks belonging to the authenticated user."""
    tasks = task_service.list_tasks(
        db=db,
        user_id=current_user.id,
        status_filter=status_filter,
        priority_filter=priority,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    if status_filter == "overdue":
        return [
            TaskResponse.model_validate(task).model_copy(update={"status": "overdue"})
            for task in tasks
        ]
    return tasks


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new task."""
    return task_service.create_task(
        db=db,
        user_id=current_user.id,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        priority=payload.priority,
        status_val=payload.status,
        due_date=payload.due_date,
    )


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get a single task by ID."""
    return task_service.get_task_for_user(db, current_user.id, task_id)


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update an existing task."""
    return task_service.update_task(
        db=db,
        user_id=current_user.id,
        task_id=task_id,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        clear_category=payload.clear_category
        or ("category" in payload.model_fields_set and payload.category is None),
        priority=payload.priority,
        status_val=payload.status,
        due_date=payload.due_date,
        clear_due_date=payload.clear_due_date,
    )


@router.post("/{task_id}/complete", response_model=TaskResponse)
def complete_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mark a task as completed."""
    return task_service.complete_task(db, current_user.id, task_id)


@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a task."""
    return task_service.delete_task(db, current_user.id, task_id)
