"""AI chatbot and conversation history endpoints."""

import json
import logging
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, WebSocket, status
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketDisconnect, WebSocketState
from sqlalchemy.orm import Session

from app.ai.assistant import _load_vosk_model, run_chat_turn, transcribe_audio, verify_ai_connection
from app.config import AI_PROVIDERS, _is_placeholder_key, get_settings, update_env_values
from app.database import get_db
from app.models.conversation import Conversation, Message
from app.models.user import User
from app.schemas.chat import (
    AIConfigureRequest,
    AIStatusResponse,
    ChatRequest,
    ChatResponse,
    ConversationDetailResponse,
    ConversationResponse,
    MessageResponse,
    ToolExecutionLog,
)
from app.utils.rate_limit import limit_ai, limit_general
from app.utils.security import decode_access_token, get_current_user
from app.utils.time_utils import utcnow_naive

router = APIRouter(prefix="/api/ai", tags=["AI Assistant"])
logger = logging.getLogger(__name__)
MAX_TRANSCRIPTION_BYTES = 25 * 1024 * 1024
MAX_COMMAND_STREAM_BYTES = 16_000 * 2 * 60
MAX_WAKE_STREAM_BYTES = 16_000 * 2 * 60 * 10
TRANSCRIPTION_LANGUAGES = {"en-US", "fr-FR", "de-DE"}
TRANSCRIPTION_CONTENT_TYPES = {
    "audio/mp4",
    "audio/mpeg",
    "audio/mpga",
    "audio/m4a",
    "audio/ogg",
    "audio/wav",
    "audio/webm",
    "audio/x-m4a",
}


def _get_user_conversation(db: Session, user_id: int, conversation_id: int) -> Conversation:
    conv = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .first()
    )
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Conversation #{conversation_id} not found.",
        )
    return conv


def _to_message_response(msg: Message) -> MessageResponse:
    tool_logs: list[ToolExecutionLog] = []
    if msg.tool_metadata:
        try:
            raw_list = json.loads(msg.tool_metadata)
            if isinstance(raw_list, list):
                tool_logs = [ToolExecutionLog(**item) for item in raw_list]
        except (json.JSONDecodeError, TypeError, ValueError):
            tool_logs = []
    return MessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=msg.content,
        tool_executions=tool_logs,
        created_at=msg.created_at,
    )


def _build_ai_status() -> AIStatusResponse:
    settings = get_settings()
    provider = getattr(settings, "active_provider", "openai")
    provider_label = getattr(settings, "active_provider_label", "OpenAI")
    model = getattr(settings, "active_model", getattr(settings, "openai_model", "gpt-4o-mini"))
    configured = getattr(settings, "is_ai_configured", getattr(settings, "is_openai_configured", False))
    key_empty = getattr(settings, "ai_key_is_empty", getattr(settings, "openai_key_is_empty", True))
    env_key = (AI_PROVIDERS.get(provider, {}).get("env_key") or "OPENAI_API_KEY")

    if not configured:
        message = (
            f"{env_key} is empty in backend/.env. Choose a provider below (Free Google Gemini, Free Groq, Local Ollama, or OpenAI) to finish setup."
            if key_empty
            else f"{env_key} in backend/.env is a placeholder, not a real key. Enter a valid key or switch to Local Ollama below."
        )
        return AIStatusResponse(
            configured=False,
            provider=provider,
            provider_label=provider_label,
            model=model,
            status="missing",
            message=message,
        )

    verified, message = verify_ai_connection()
    return AIStatusResponse(
        configured=verified,
        provider=provider,
        provider_label=provider_label,
        model=model,
        status="ready" if verified else "error",
        message=message,
    )


@router.get("/status", response_model=AIStatusResponse, dependencies=[Depends(limit_general)])
def get_ai_status(current_user: User = Depends(get_current_user)):
    """Verify active AI provider configuration without exposing API keys."""
    return _build_ai_status()


@router.post(
    "/transcribe",
    dependencies=[Depends(limit_ai), Depends(get_current_user)],
)
async def transcribe_voice_command(
    file: UploadFile = File(...),
):
    """Transcribe a user-recorded audio clip without persisting the uploaded audio."""
    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    if content_type not in TRANSCRIPTION_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported audio format. Record audio as WebM, MP4, Ogg, WAV, or MPEG.",
        )

    try:
        audio_data = await file.read(MAX_TRANSCRIPTION_BYTES + 1)
    finally:
        await file.close()

    if not audio_data:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The recording is empty. Record a voice command and try again.",
        )
    if len(audio_data) > MAX_TRANSCRIPTION_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="The recording exceeds the 25 MB limit. Record a shorter command.",
        )

    text = await run_in_threadpool(
        transcribe_audio,
        audio_data,
        file.filename or "voice-command.webm",
        content_type,
    )
    return {"text": text}


@router.websocket("/transcribe/stream")
async def transcribe_voice_stream(
    websocket: WebSocket,
    db: Session = Depends(get_db),
):
    """Transcribe PCM audio incrementally with the selected local Vosk model."""
    await websocket.accept()
    try:
        auth_message = await websocket.receive_json()
        if not isinstance(auth_message, dict):
            await websocket.send_json({"type": "error", "message": "Invalid authentication message."})
            await websocket.close(code=4401)
            return
        token = auth_message.get("token")
        if not isinstance(token, str) or not token:
            await websocket.send_json({"type": "error", "message": "Authentication required."})
            await websocket.close(code=4401)
            return

        try:
            payload = decode_access_token(token)
            user_id = int(payload["sub"])
        except (HTTPException, KeyError, TypeError, ValueError):
            await websocket.send_json({"type": "error", "message": "Invalid authentication token."})
            await websocket.close(code=4401)
            return
        if not db.query(User.id).filter(User.id == user_id).first():
            await websocket.send_json({"type": "error", "message": "User account not found."})
            await websocket.close(code=4401)
            return

        start_message = await websocket.receive_json()
        if not isinstance(start_message, dict):
            await websocket.send_json({"type": "error", "message": "Invalid stream configuration."})
            await websocket.close(code=4400)
            return
        language = start_message.get("language", "en-US")
        sample_rate = start_message.get("sample_rate")
        mode = start_message.get("mode", "command")
        if not isinstance(mode, str) or mode not in {"command", "wake"}:
            await websocket.send_json({"type": "error", "message": "Unsupported transcription mode."})
            await websocket.close(code=4400)
            return
        if not isinstance(language, str) or language not in TRANSCRIPTION_LANGUAGES:
            await websocket.send_json(
                {"type": "error", "message": "Unsupported language. Choose English, French, or German."}
            )
            await websocket.close(code=4400)
            return
        if type(sample_rate) is not int or sample_rate != 16000:
            await websocket.send_json(
                {"type": "error", "message": "Audio must be streamed at 16 kHz. Restart recording and try again."}
            )
            await websocket.close(code=4400)
            return

        try:
            from vosk import KaldiRecognizer
        except ImportError as exc:
            logger.exception("Vosk is unavailable for live transcription.")
            await websocket.send_json(
                {"type": "error", "message": "Local speech packages are missing on the SHARQI server."}
            )
            await websocket.close(code=1011)
            return

        model = await run_in_threadpool(_load_vosk_model, language)
        recognizer = KaldiRecognizer(model, sample_rate)
        await websocket.send_json({"type": "ready"})
        total_audio_bytes = 0
        audio_byte_limit = MAX_WAKE_STREAM_BYTES if mode == "wake" else MAX_COMMAND_STREAM_BYTES
        completed_segments: list[str] = []
        previous_partial = ""

        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
            if message.get("text") is not None:
                try:
                    control = json.loads(message["text"])
                except json.JSONDecodeError:
                    await websocket.send_json({"type": "error", "message": "Invalid stream control message."})
                    continue
                if not isinstance(control, dict):
                    await websocket.send_json({"type": "error", "message": "Invalid stream control message."})
                    continue
                if control.get("type") == "stop":
                    result = json.loads(await run_in_threadpool(recognizer.FinalResult))
                    final_segment = result.get("text", "").strip()
                    if final_segment:
                        completed_segments.append(final_segment)
                    text = " ".join(completed_segments).strip()
                    await websocket.send_json(
                        {
                            "type": "final",
                            "text": text,
                            "message": "" if text else "No speech was recognized. Try again in a quieter environment.",
                        }
                    )
                    return
                await websocket.send_json({"type": "error", "message": "Unsupported stream control message."})
                continue

            audio_chunk = message.get("bytes")
            if not audio_chunk:
                continue
            if len(audio_chunk) % 2:
                await websocket.send_json(
                    {"type": "error", "message": "Invalid audio frame. Restart recording and try again."}
                )
                await websocket.close(code=1003)
                return
            total_audio_bytes += len(audio_chunk)
            if total_audio_bytes > audio_byte_limit:
                if mode == "wake":
                    await websocket.send_json(
                        {"type": "error", "message": "Wake-word listening reached its 10-minute session limit."}
                    )
                    await websocket.close(code=1000)
                    return
                await websocket.send_json(
                    {"type": "error", "message": "Recording reached its 60-second limit. Stop and try again."}
                )
                await websocket.close(code=1009)
                return
            is_segment_complete = await run_in_threadpool(recognizer.AcceptWaveform, audio_chunk)
            if is_segment_complete:
                segment = json.loads(await run_in_threadpool(recognizer.Result))
                text = segment.get("text", "").strip()
                if text:
                    completed_segments.append(text)
                    complete_text = " ".join(completed_segments)
                    await websocket.send_json(
                        {"type": "partial", "text": complete_text, "final_segment": True}
                    )
                    previous_partial = ""
            else:
                partial = json.loads(await run_in_threadpool(recognizer.PartialResult))
                partial_text = partial.get("partial", "").strip()
                combined_text = " ".join(completed_segments + ([partial_text] if partial_text else []))
                if combined_text and combined_text != previous_partial:
                    await websocket.send_json(
                        {"type": "partial", "text": combined_text, "final_segment": False}
                    )
                    previous_partial = combined_text
    except WebSocketDisconnect:
        return
    except HTTPException as exc:
        logger.error("Live transcription setup failed: %s", exc.detail)
        try:
            await websocket.send_json({"type": "error", "message": str(exc.detail)})
        except (RuntimeError, WebSocketDisconnect):
            pass
    except (OSError, RuntimeError, ValueError) as exc:
        logger.exception("Live speech transcription failed.")
        try:
            await websocket.send_json(
                {"type": "error", "message": "Local transcription failed. Check the server logs and try again."}
            )
        except (RuntimeError, WebSocketDisconnect):
            pass
    finally:
        if websocket.application_state == WebSocketState.CONNECTED:
            try:
                await websocket.close()
            except RuntimeError:
                logger.debug("Transcription WebSocket was already closed.")


@router.post("/configure", response_model=AIStatusResponse, dependencies=[Depends(limit_general)])
def configure_ai_provider(
    payload: AIConfigureRequest,
    current_user: User = Depends(get_current_user),
):
    """Save AI provider configuration to backend/.env, reload settings, and verify live connectivity."""
    spec = AI_PROVIDERS[payload.provider]
    updates: dict[str, str] = {"AI_PROVIDER": payload.provider}

    if spec["requires_key"]:
        raw_key = (payload.api_key or "").strip()
        if raw_key:
            if _is_placeholder_key(raw_key):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Please enter your real API key, not a placeholder string.",
                )
            updates[spec["env_key"]] = raw_key
        else:
            # Allow switching to an already-configured provider without re-entering its key
            current_settings = get_settings()
            existing = getattr(current_settings, f"{payload.provider}_api_key", "")
            if _is_placeholder_key(existing):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"An API key is required for {spec['label']}.",
                )

    if payload.model and payload.model.strip():
        updates[spec["model_env"]] = payload.model.strip()

    if payload.provider == "ollama" and payload.base_url and payload.base_url.strip():
        updates["OLLAMA_BASE_URL"] = payload.base_url.strip()

    update_env_values(updates)
    return _build_ai_status()


@router.get("/conversations", response_model=list[ConversationResponse], dependencies=[Depends(limit_general)])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List conversations owned by the authenticated user."""
    convs = (
        db.query(Conversation)
        .filter(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .all()
    )
    return [
        ConversationResponse(
            id=c.id,
            user_id=c.user_id,
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
            message_count=len(c.messages),
        )
        for c in convs
    ]


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(limit_general)])
def create_conversation(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Start a new empty conversation."""
    now = utcnow_naive()
    conv = Conversation(
        user_id=current_user.id,
        title="New Conversation",
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return ConversationResponse(
        id=conv.id,
        user_id=conv.user_id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        message_count=0,
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse, dependencies=[Depends(limit_general)])
def get_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve a conversation and all of its messages."""
    conv = _get_user_conversation(db, current_user.id, conversation_id)
    return ConversationDetailResponse(
        id=conv.id,
        user_id=conv.user_id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[_to_message_response(m) for m in conv.messages],
    )


@router.post("/conversations/{conversation_id}/clear", dependencies=[Depends(limit_general)])
def clear_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Clear all messages inside a conversation."""
    conv = _get_user_conversation(db, current_user.id, conversation_id)
    db.query(Message).filter(Message.conversation_id == conv.id).delete()
    conv.title = "New Conversation"
    conv.updated_at = utcnow_naive()
    db.commit()
    return {"conversation_id": conv.id, "cleared": True}


@router.delete("/conversations/{conversation_id}", dependencies=[Depends(limit_general)])
def delete_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a conversation and its messages."""
    conv = _get_user_conversation(db, current_user.id, conversation_id)
    db.delete(conv)
    db.commit()
    return {"conversation_id": conversation_id, "deleted": True}


@router.post("/chat", response_model=ChatResponse, dependencies=[Depends(limit_ai)])
def chat(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send a message to Smart AI Assistant with function calling & DB persistence."""
    now = utcnow_naive()

    if payload.conversation_id is not None:
        conv = _get_user_conversation(db, current_user.id, payload.conversation_id)
    else:
        snippet = payload.message[:48] + ("..." if len(payload.message) > 48 else "")
        conv = Conversation(
            user_id=current_user.id,
            title=snippet or "New Conversation",
            created_at=now,
            updated_at=now,
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)

    history = [
        {"role": m.role, "content": m.content}
        for m in conv.messages
        if m.role in ("user", "assistant")
    ]

    # Call OpenAI before saving messages if AI is unconfigured, OR save user message?
    # Calling run_chat_turn first ensures failed API calls don't leave dangling unanswered user messages.
    reply_text, tool_logs, model_used = run_chat_turn(
        db=db,
        user=current_user,
        history_messages=history,
        user_message=payload.message,
        tz_offset_minutes=payload.timezone_offset_minutes or 0,
        timezone_name=payload.timezone_name or "UTC",
        local_time_iso=payload.local_time_iso,
    )

    msg_now = utcnow_naive()
    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=payload.message,
        created_at=msg_now,
    )
    db.add(user_msg)
    db.flush()

    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=reply_text,
        tool_metadata=json.dumps([t.model_dump() for t in tool_logs]) if tool_logs else None,
        created_at=utcnow_naive(),
    )
    db.add(assistant_msg)

    if conv.title == "New Conversation":
        conv.title = payload.message[:48] + ("..." if len(payload.message) > 48 else "")
    conv.updated_at = utcnow_naive()

    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    db.refresh(conv)

    return ChatResponse(
        conversation_id=conv.id,
        conversation_title=conv.title,
        user_message=_to_message_response(user_msg),
        assistant_message=_to_message_response(assistant_msg),
        tool_executions=tool_logs,
        model_used=model_used,
    )
