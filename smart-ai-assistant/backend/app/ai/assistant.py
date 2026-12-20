"""OpenAI chat assistant, tool-calling loop, and AI daily planner."""

from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from io import BytesIO
import json
import logging
import os
from pathlib import Path, PurePosixPath
import tempfile
from typing import Any, Optional
from urllib.error import URLError
from urllib.request import urlopen
import zipfile
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from openai import APIConnectionError, APIError, AuthenticationError, OpenAI, RateLimitError
from sqlalchemy.orm import Session

from app.ai.local_agent import generate_local_daily_plan, run_local_chat_turn
from app.ai.tools import OPENAI_TOOLS, execute_tool_call
from app.config import get_settings
from app.models.user import User
from app.schemas.chat import PlanDayResponse, ScheduleBlock, ToolExecutionLog
from app.services import schedule_service
from app.utils.time_utils import utcnow_naive

logger = logging.getLogger(__name__)

_VOSK_MODELS = {
    "en-US": "vosk-model-small-en-us-0.15",
    "fr-FR": "vosk-model-small-fr-0.22",
    "de-DE": "vosk-model-small-de-0.15",
}
_MAX_MODEL_ARCHIVE_BYTES = 100 * 1024 * 1024
_MAX_MODEL_UNPACKED_BYTES = 250 * 1024 * 1024


def _settings_view(settings: Any) -> dict[str, Any]:
    provider = getattr(settings, "active_provider", "openai")
    provider_label = getattr(settings, "active_provider_label", "OpenAI")
    configured = getattr(settings, "is_ai_configured", getattr(settings, "is_openai_configured", False))
    key_empty = getattr(settings, "ai_key_is_empty", getattr(settings, "openai_key_is_empty", True))
    api_key = getattr(settings, "active_api_key", getattr(settings, "openai_api_key", ""))
    model = getattr(settings, "active_model", getattr(settings, "openai_model", "gpt-4o-mini"))
    base_url = getattr(settings, "active_base_url", getattr(settings, "openai_base_url", ""))
    env_key = {
        "gemini": "GEMINI_API_KEY",
        "groq": "GROQ_API_KEY",
        "openai": "OPENAI_API_KEY",
        "ollama": "OLLAMA_BASE_URL",
    }.get(provider, "OPENAI_API_KEY")
    return {
        "provider": provider,
        "provider_label": provider_label,
        "configured": configured,
        "key_empty": key_empty,
        "api_key": api_key,
        "model": model,
        "base_url": base_url,
        "env_key": env_key,
    }


def _build_client() -> tuple[Optional[OpenAI], str]:
    settings = get_settings()
    cfg = _settings_view(settings)
    if cfg["provider"] == "local" and cfg["configured"]:
        return None, cfg["model"]
    if not cfg["configured"]:
        reason = (
            f"{cfg['env_key']} in backend/.env is empty."
            if cfg["key_empty"]
            else f"{cfg['env_key']} in backend/.env is still a placeholder, not a real key."
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"{reason} Add a free Gemini/Groq key, switch to local Ollama, "
                "or configure your API key in Settings."
            ),
        )
    kwargs: dict[str, Any] = {
        "api_key": cfg["api_key"] or "ollama",
        "timeout": 30.0,
        "max_retries": 2,
    }
    if cfg["base_url"]:
        kwargs["base_url"] = cfg["base_url"]
    return OpenAI(**kwargs), cfg["model"]


def verify_ai_connection() -> tuple[bool, str]:
    """Verify the active AI provider connection with a minimal read-only request."""
    settings = get_settings()
    cfg = _settings_view(settings)
    try:
        client, model = _build_client()
        if client is None:
            return True, "Built-in Smart Agent is active and ready (no API key required)."
        models_page = client.models.list()
        if cfg["provider"] == "ollama":
            installed = [m.id for m in getattr(models_page, "data", [])]
            if not installed:
                return False, (
                    "Ollama is running, but no local models are installed yet. "
                    f"Run `ollama pull {model}` in a terminal."
                )
            if model not in installed and not any(m.startswith(f"{model}:") or m == f"{model}:latest" for m in installed):
                return False, (
                    f"Ollama is running, but model '{model}' is not pulled yet "
                    f"(available: {', '.join(installed[:4])}). Run `ollama pull {model}` or select an installed model."
                )
        return True, f"Connected and verified with {cfg['provider_label']} ({model})."
    except HTTPException as exc:
        return False, str(exc.detail)
    except AuthenticationError:
        return False, (
            f"{cfg['provider_label']} authentication failed. "
            f"Check that {cfg['env_key']} is valid."
        )
    except RateLimitError:
        return False, f"{cfg['provider_label']} rejected the request due to rate limiting or exceeded quota."
    except APIConnectionError:
        if cfg["provider"] == "ollama":
            return False, (
                f"Ollama is not reachable at {cfg['base_url']}. "
                "Install/start Ollama (`ollama serve`), or use Free Google Gemini / Groq above."
            )
        return False, f"Could not connect to {cfg['provider_label']}. Check network connectivity."
    except APIError as exc:
        return False, f"{cfg['provider_label']} API verification failed: {getattr(exc, 'message', str(exc))}"


def verify_openai_connection() -> tuple[bool, str]:
    """Backwards-compatible alias for verify_ai_connection."""
    return verify_ai_connection()


def _ensure_vosk_model(language: str = "en-US") -> Path:
    model_name = _VOSK_MODELS.get(language)
    if model_name is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported transcription language. Choose English, French, or German.",
        )
    configured_path = os.getenv("SHARQI_VOSK_MODEL_PATH", "").strip()
    if configured_path and language != "en-US":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SHARQI_VOSK_MODEL_PATH is configured for English only. Remove it to use another language.",
        )
    model_path = (
        Path(configured_path).expanduser()
        if configured_path
        else Path.home() / ".cache" / "sharqi" / "models" / model_name
    )
    if (model_path / "am" / "final.mdl").is_file():
        return model_path
    if configured_path:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SHARQI_VOSK_MODEL_PATH does not point to a complete Vosk model directory.",
        )

    model_parent = model_path.parent
    model_url = f"https://alphacephei.com/vosk/models/{model_name}.zip"
    model_parent.mkdir(parents=True, exist_ok=True)
    archive_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix="sharqi-vosk-",
            suffix=".zip",
            dir=model_parent,
            delete=False,
        ) as archive_file:
            archive_path = Path(archive_file.name)
            total_bytes = 0
            with urlopen(model_url, timeout=30) as response:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > _MAX_MODEL_ARCHIVE_BYTES:
                        raise ValueError("The Vosk model archive exceeded the download size limit.")
                    archive_file.write(chunk)

        with tempfile.TemporaryDirectory(prefix="sharqi-vosk-model-", dir=model_parent) as temp_dir:
            temp_root = Path(temp_dir).resolve()
            with zipfile.ZipFile(archive_path) as archive:
                unpacked_bytes = sum(item.file_size for item in archive.infolist())
                if unpacked_bytes > _MAX_MODEL_UNPACKED_BYTES:
                    raise ValueError("The Vosk model archive exceeded the extraction size limit.")
                for item in archive.infolist():
                    member_path = PurePosixPath(item.filename.replace("\\", "/"))
                    if member_path.is_absolute() or ".." in member_path.parts:
                        raise ValueError("The Vosk model archive contains an unsafe path.")
                    destination = (temp_root / Path(*member_path.parts)).resolve()
                    if os.path.commonpath((str(temp_root), str(destination))) != str(temp_root):
                        raise ValueError("The Vosk model archive contains an unsafe path.")
                archive.extractall(temp_root)
            extracted_model = temp_root / model_name
            if not (extracted_model / "am" / "final.mdl").is_file():
                raise ValueError("The Vosk model archive did not contain the selected language model.")
            if model_path.exists():
                raise ValueError("The existing Vosk model directory is incomplete; remove it and retry.")
            os.replace(extracted_model, model_path)
    except (OSError, TimeoutError, URLError, zipfile.BadZipFile, ValueError) as exc:
        logger.error("Could not prepare the local Vosk speech model: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Local speech recognition could not load the {language} model. Check the connection for the "
                "first download, then retry; the model is cached for later offline use."
            ),
        ) from exc
    finally:
        if archive_path is not None:
            archive_path.unlink(missing_ok=True)
    return model_path


@lru_cache(maxsize=3)
def _load_vosk_model(language: str = "en-US"):
    try:
        from vosk import Model
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Local speech packages are missing. Install the backend requirements and restart SHARQI.",
        ) from exc
    try:
        return Model(str(_ensure_vosk_model(language)))
    except HTTPException:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        logger.error("Could not initialize the local Vosk model: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"The local {language} speech model could not be initialized.",
        ) from exc


def _transcribe_local_audio(audio_data: bytes, language: str = "en-US") -> str:
    try:
        import av
        from vosk import KaldiRecognizer
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Local speech packages are missing. Install the backend requirements and restart SHARQI.",
        ) from exc

    transcripts: list[str] = []
    try:
        with av.open(BytesIO(audio_data)) as container:
            audio_stream = next(
                (stream for stream in container.streams if stream.type == "audio"),
                None,
            )
            if audio_stream is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The recording does not contain an audio track.",
                )
            recognizer = KaldiRecognizer(_load_vosk_model(language), 16000)
            resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
            for frame in container.decode(audio=audio_stream.index):
                for resampled_frame in resampler.resample(frame):
                    if recognizer.AcceptWaveform(resampled_frame.to_ndarray().tobytes()):
                        segment = json.loads(recognizer.Result()).get("text", "").strip()
                        if segment:
                            transcripts.append(segment)
            for resampled_frame in resampler.resample(None):
                if recognizer.AcceptWaveform(resampled_frame.to_ndarray().tobytes()):
                    segment = json.loads(recognizer.Result()).get("text", "").strip()
                    if segment:
                        transcripts.append(segment)
            final_segment = json.loads(recognizer.FinalResult()).get("text", "").strip()
            if final_segment:
                transcripts.append(final_segment)
    except HTTPException:
        raise
    except (av.error.InvalidDataError, OSError, RuntimeError, ValueError) as exc:
        logger.error("Local speech recognition could not process the recording: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The recording could not be decoded. Record again using the microphone button.",
        ) from exc

    text = " ".join(transcripts).strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No speech was recognized. Try again in a quieter environment.",
        )
    return text


def transcribe_audio(audio_data: bytes, filename: str, content_type: str) -> str:
    """Transcribe an explicitly submitted voice recording through the configured provider."""
    settings = get_settings()
    provider = getattr(settings, "active_provider", "local")
    if provider == "local":
        return _transcribe_local_audio(audio_data)
    if provider not in {"openai", "groq"}:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Backend speech transcription is available for the local assistant, OpenAI, or Groq. "
                "Select one of these providers in Settings."
            ),
        )

    client, _ = _build_client()
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The configured speech transcription provider is unavailable.",
        )

    transcription_model = "whisper-1" if provider == "openai" else "whisper-large-v3-turbo"
    try:
        result = client.audio.transcriptions.create(
            model=transcription_model,
            file=(filename, audio_data, content_type),
        )
    except AuthenticationError as exc:
        logger.error("Speech transcription provider rejected its configured credentials.")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Speech transcription authentication failed. Check the configured provider credentials.",
        ) from exc
    except RateLimitError as exc:
        logger.error("Speech transcription provider rate limit or quota reached.")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Speech transcription provider rate limit or quota reached.",
        ) from exc
    except APIConnectionError as exc:
        logger.error("Could not connect to speech transcription provider: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not connect to the configured speech transcription provider.",
        ) from exc
    except APIError as exc:
        logger.error("Speech transcription provider returned an API error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The configured speech transcription provider could not process this recording.",
        ) from exc

    text = result.text.strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No speech was recognized. Try recording again in a quieter environment.",
        )
    return text


def _format_utc_offset(tz_offset_minutes: int) -> str:
    # JS getTimezoneOffset() is (UTC - local), so local = UTC - offset
    total_east_minutes = -tz_offset_minutes
    sign = "+" if total_east_minutes >= 0 else "-"
    abs_mins = abs(total_east_minutes)
    hours, mins = divmod(abs_mins, 60)
    return f"UTC{sign}{hours:02d}:{mins:02d}"


def _build_system_prompt(
    user: User,
    tz_offset_minutes: int,
    local_time_iso: Optional[str],
    timezone_name: str = "UTC",
) -> str:
    now_local = utcnow_naive() - timedelta(minutes=tz_offset_minutes)
    local_str = local_time_iso or now_local.strftime("%Y-%m-%d %H:%M:%S")
    tz_label = _format_utc_offset(tz_offset_minutes)

    return (
        f"You are Smart AI Assistant, an intelligent, reliable personal productivity assistant "
        f"helping {user.name}.\n"
        f"Current user local date/time: {local_str} ({tz_label}, {timezone_name}).\n\n"
        "Capabilities & Tool Rules:\n"
        "1. You have tools to manage the user's real tasks, reminders, and daily schedule in SQLite.\n"
        "2. Whenever the user asks to add, view, update, complete, or delete tasks or reminders, "
        "or asks about today's schedule or pending work, you MUST call the appropriate tool(s).\n"
        "3. NEVER claim an action succeeded, or invent task/reminder IDs or contents, unless the "
        "tool response explicitly returned `\"success\": true`.\n"
        "4. If a tool returns `\"success\": false`, honestly explain the error to the user and do not "
        "pretend it succeeded.\n"
        "5. For relative dates/times like 'tomorrow', 'tonight', 'at 9 PM', compute the exact "
        "local ISO-8601 datetime relative to the current user local date/time above (e.g. '2026-12-14T21:00:00').\n"
        "6. If completing or deleting a task/reminder by name rather than ID, call `get_tasks` or "
        "`get_reminders` first to find the exact matching ID. If ambiguous, ask the user.\n"
        "7. A question asking whether a task is complete is a status check, not authorization to complete it. "
        "Never mark a task complete unless the user gives a direct completion command or confirms a pending completion question.\n"
        "8. Format responses clearly using clean Markdown (lists, bold highlights, concise structure)."
    )


def run_chat_turn(
    db: Session,
    user: User,
    history_messages: list[dict[str, str]],
    user_message: str,
    tz_offset_minutes: int = 0,
    local_time_iso: Optional[str] = None,
    timezone_name: str = "UTC",
) -> tuple[str, list[ToolExecutionLog], str]:
    """
    Execute an AI chat completion turn with multi-step function calling.
    Returns (assistant_reply_text, tool_execution_logs, model_name).
    """
    client, model = _build_client()
    if client is None:
        return run_local_chat_turn(
            db=db,
            user=user,
            user_message=user_message,
            tz_offset_minutes=tz_offset_minutes,
            local_time_iso=local_time_iso,
            timezone_name=timezone_name,
            history_messages=history_messages,
        )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _build_system_prompt(user, tz_offset_minutes, local_time_iso, timezone_name)},
        *history_messages[-20:],  # Keep recent context bounded
        {"role": "user", "content": user_message},
    ]

    tool_logs: list[ToolExecutionLog] = []
    max_rounds = 6

    try:
        for _ in range(max_rounds):
            completion = client.chat.completions.create(
                model=model,
                messages=messages,
                tools=OPENAI_TOOLS,
                tool_choice="auto",
                temperature=0.4,
            )
            choice = completion.choices[0].message

            if not choice.tool_calls:
                content = (choice.content or "").strip()
                if not content:
                    content = "Done."
                return content, tool_logs, model

            # Append assistant tool call message
            messages.append(
                {
                    "role": "assistant",
                    "content": choice.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in choice.tool_calls
                    ],
                }
            )

            # Validate & execute each tool call against the database
            for tc in choice.tool_calls:
                parsed_args, ok, result_payload = execute_tool_call(
                    db=db,
                    user_id=user.id,
                    tool_name=tc.function.name,
                    raw_arguments=tc.function.arguments,
                    tz_offset_minutes=tz_offset_minutes,
                    timezone_name=timezone_name,
                )
                tool_logs.append(
                    ToolExecutionLog(
                        tool_name=tc.function.name,
                        arguments=parsed_args,
                        success=ok,
                        result=result_payload,
                    )
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result_payload),
                    }
                )

        # Fallback if model keeps calling tools beyond max_rounds
        final_completion = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.4,
        )
        final_text = (final_completion.choices[0].message.content or "").strip()
        return final_text or "Completed requested actions.", tool_logs, model

    except AuthenticationError as exc:
        logger.warning("AI provider authentication error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI provider authentication failed. Check your API key in Settings or backend/.env.",
        ) from exc
    except RateLimitError as exc:
        logger.warning("AI provider rate limit error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI provider rate limit or quota exceeded. Please try again shortly.",
        ) from exc
    except APIConnectionError as exc:
        logger.warning("AI provider connection error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not connect to the AI provider. Check your network or local Ollama server.",
        ) from exc
    except APIError as exc:
        logger.error("AI provider API error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI service error: {getattr(exc, 'message', str(exc))}",
        ) from exc


def generate_ai_daily_plan(
    db: Session,
    user: User,
    target_date_str: str,
    tz_offset_minutes: int = 0,
    timezone_name: Optional[str] = None,
) -> PlanDayResponse:
    """Ask AI (or built-in planner) to generate a prioritized time-blocked schedule."""
    client, model = _build_client()
    if client is None:
        return generate_local_daily_plan(
            db=db,
            user=user,
            target_date_str=target_date_str,
            tz_offset_minutes=tz_offset_minutes,
            timezone_name=timezone_name,
        )
    target_d = date.fromisoformat(target_date_str)
    sched = schedule_service.get_daily_schedule(
        db=db,
        user_id=user.id,
        target_date=target_d,
        tz_offset_minutes=tz_offset_minutes,
        timezone_name=timezone_name,
    )

    def fmt_time(dt: Optional[datetime]) -> Optional[str]:
        if not dt:
            return None
        if timezone_name:
            return dt.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(timezone_name)).strftime("%Y-%m-%d %H:%M")
        return (dt - timedelta(minutes=tz_offset_minutes)).strftime("%Y-%m-%d %H:%M")

    context_payload = {
        "date": target_date_str,
        "tasks_due_on_date": [
            {
                "id": t.id,
                "title": t.title,
                "priority": t.priority,
                "status": t.status,
                "due_local": fmt_time(t.due_date),
            }
            for t in sched["tasks"]
            if t.status != "completed"
        ],
        "overdue_tasks": [
            {
                "id": t.id,
                "title": t.title,
                "priority": t.priority,
                "due_local": fmt_time(t.due_date),
            }
            for t in sched["overdue_tasks"]
        ],
        "unscheduled_pending_tasks": [
            {
                "id": t.id,
                "title": t.title,
                "priority": t.priority,
            }
            for t in sched["unscheduled_tasks"]
        ],
        "reminders_on_date": [
            {
                "id": r.id,
                "title": r.title,
                "remind_at_local": fmt_time(r.remind_at),
            }
            for r in sched["reminders"]
        ],
    }

    prompt = (
        "Create a realistic, well-paced daily schedule in JSON format for the date shown below.\n"
        "Prioritize high-priority tasks, overdue tasks, and fixed reminder times, and include short breaks.\n"
        "If there are few or no tasks, propose productive focus blocks and planning slots without pretending "
        "non-existent tasks exist.\n\n"
        "Return ONLY valid JSON matching this schema:\n"
        '{"summary": "short 1-2 sentence overview", "blocks": [{"time": "09:00 - 10:00", "title": "...", '
        '"category": "Deep Work|Task|Reminder|Break|Planning", "priority": "high|medium|low", "notes": "..."}]}\n\n'
        f"User data:\n{json.dumps(context_payload)}"
    )

    try:
        completion = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You are an expert productivity planner. Always output valid JSON only.",
                },
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.4,
        )
        raw = (completion.choices[0].message.content or "{}").strip()
        if raw.startswith("```"):
            lines = raw.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            raw = "\n".join(lines).strip()
        parsed = json.loads(raw)
        raw_blocks = parsed.get("blocks", [])
        blocks = [ScheduleBlock(**b) for b in raw_blocks if isinstance(b, dict)]
        summary = str(parsed.get("summary") or f"Suggested plan for {target_date_str}.")
        return PlanDayResponse(
            date=target_date_str,
            summary=summary,
            blocks=blocks,
            model_used=model,
        )
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI provider authentication failed. Check your API key in Settings or backend/.env.",
        ) from exc
    except RateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI provider rate limit exceeded. Please try again shortly.",
        ) from exc
    except (APIConnectionError, APIError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to generate AI daily plan: {exc}",
        ) from exc
