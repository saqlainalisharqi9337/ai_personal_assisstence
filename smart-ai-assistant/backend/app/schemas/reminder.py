"""Reminder request and response schemas."""

from typing import Literal, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import UTCDatetime

ReminderStatus = Literal["pending", "delivered", "dismissed", "completed"]
RecurrenceRule = Literal["none", "daily", "weekly", "custom"]


class ReminderCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    remind_at: UTCDatetime
    recurrence_rule: RecurrenceRule = "none"
    recurrence_interval_days: int = Field(default=1, ge=1, le=365)
    timezone_name: str = Field(default="UTC", min_length=1, max_length=64)

    @field_validator("timezone_name")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Please provide a valid IANA timezone name.") from exc
        return value

    @model_validator(mode="after")
    def validate_custom_interval(self):
        if self.recurrence_rule == "custom" and self.recurrence_interval_days < 1:
            raise ValueError("Custom recurrence must be at least one day.")
        return self

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Reminder title cannot be empty.")
        return cleaned


class ReminderUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    remind_at: Optional[UTCDatetime] = None
    status: Optional[ReminderStatus] = None
    recurrence_rule: Optional[RecurrenceRule] = None
    recurrence_interval_days: Optional[int] = Field(default=None, ge=1, le=365)
    timezone_name: Optional[str] = Field(default=None, min_length=1, max_length=64)

    @field_validator("timezone_name")
    @classmethod
    def valid_timezone(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Please provide a valid IANA timezone name.") from exc
        return value

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Reminder title cannot be empty.")
        return cleaned


class ReminderResponse(BaseModel):
    id: int
    user_id: int
    title: str
    remind_at: UTCDatetime
    recurrence_rule: str
    recurrence_interval_days: int
    timezone_name: str
    status: str
    notified_at: Optional[UTCDatetime]
    acknowledged: bool
    created_at: UTCDatetime

    model_config = {"from_attributes": True}
