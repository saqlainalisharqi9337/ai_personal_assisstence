"""AI chat, conversation, and planning schemas."""

from typing import Any, Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import UTCDatetime


class ToolExecutionLog(BaseModel):
    tool_name: str
    arguments: dict[str, Any]
    success: bool
    result: dict[str, Any]


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    conversation_id: Optional[int] = None
    timezone_offset_minutes: Optional[int] = Field(default=0, ge=-840, le=840)
    timezone_name: Optional[str] = Field(default="UTC", min_length=1, max_length=64)
    local_time_iso: Optional[str] = Field(default=None, max_length=64)

    @field_validator("message")
    @classmethod
    def clean_message(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return cleaned


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    tool_executions: list[ToolExecutionLog] = []
    created_at: UTCDatetime


class ConversationResponse(BaseModel):
    id: int
    user_id: int
    title: str
    created_at: UTCDatetime
    updated_at: UTCDatetime
    message_count: int = 0

    model_config = {"from_attributes": True}


class ConversationDetailResponse(BaseModel):
    id: int
    user_id: int
    title: str
    created_at: UTCDatetime
    updated_at: UTCDatetime
    messages: list[MessageResponse]


class ChatResponse(BaseModel):
    conversation_id: int
    conversation_title: str
    user_message: MessageResponse
    assistant_message: MessageResponse
    tool_executions: list[ToolExecutionLog] = []
    model_used: str


class AIStatusResponse(BaseModel):
    configured: bool
    provider: str = "openai"
    provider_label: str = "OpenAI"
    model: str
    status: str = "missing"
    message: str


class AIConfigureRequest(BaseModel):
    provider: str = Field(..., pattern=r"^(local|gemini|groq|ollama|openai)$")
    api_key: Optional[str] = Field(default=None, max_length=512)
    model: Optional[str] = Field(default=None, max_length=128)
    base_url: Optional[str] = Field(default=None, max_length=256)


class PlanDayRequest(BaseModel):
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    timezone_offset_minutes: int = Field(default=0, ge=-840, le=840)
    timezone_name: Optional[str] = Field(default=None, min_length=1, max_length=64)


class ScheduleBlock(BaseModel):
    time: str
    title: str
    category: str
    priority: str = "medium"
    notes: str = ""


class PlanDayResponse(BaseModel):
    date: str
    summary: str
    blocks: list[ScheduleBlock]
    model_used: str
