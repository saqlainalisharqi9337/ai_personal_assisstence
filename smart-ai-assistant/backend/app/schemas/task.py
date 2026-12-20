"""Task request and response schemas."""

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import UTCDatetime

TaskPriority = Literal["low", "medium", "high"]
TaskStatus = Literal["pending", "in_progress", "completed"]


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    category: Optional[str] = Field(default=None, max_length=80)
    priority: TaskPriority = "medium"
    status: TaskStatus = "pending"
    due_date: Optional[UTCDatetime] = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Task title cannot be empty.")
        return cleaned


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    category: Optional[str] = Field(default=None, max_length=80)
    priority: Optional[TaskPriority] = None
    status: Optional[TaskStatus] = None
    due_date: Optional[UTCDatetime] = None
    clear_due_date: bool = False
    clear_category: bool = False

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Task title cannot be empty.")
        return cleaned


class TaskResponse(BaseModel):
    id: int
    user_id: int
    title: str
    description: Optional[str]
    category: Optional[str] = None
    priority: str
    status: str
    due_date: Optional[UTCDatetime]
    completed_at: Optional[UTCDatetime]
    created_at: UTCDatetime
    updated_at: UTCDatetime

    model_config = {"from_attributes": True}
