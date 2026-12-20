"""Comprehensive backend integration tests for Smart AI Assistant."""

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai.tools import _parse_ai_datetime, execute_tool_call
from app.ai.assistant import transcribe_audio
from app.config import Settings
from app.database import Base, get_db
from app.main import app
from app.models.reminder import Reminder
from app.models.user import User
from app.scheduler import reminder_scheduler
from app.services.schedule_service import _utc_day_bounds


@pytest.fixture()
def test_db_session(tmp_path: Path):
    db_file = tmp_path / "test_assistant.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    original_session_local = reminder_scheduler.SessionLocal
    reminder_scheduler.SessionLocal = TestingSessionLocal

    try:
        yield TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        reminder_scheduler.SessionLocal = original_session_local
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(test_db_session):
    with TestClient(app) as c:
        yield c


def register_and_login(client: TestClient, name: str, email: str, password: str = "secret123"):
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return data["access_token"], data["user"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_auth_flow_and_profile(client: TestClient):
    token, user = register_and_login(client, "Alice", "alice@example.com", "password123")
    assert user["email"] == "alice@example.com"

    # Duplicate email fails
    dup = client.post(
        "/api/auth/register",
        json={"name": "Alice 2", "email": "alice@example.com", "password": "password123"},
    )
    assert dup.status_code == 409

    # Login works
    login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "password123"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["name"] == "Alice"

    # Wrong password rejected
    bad = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "wrongpassword"},
    )
    assert bad.status_code == 401

    # Protected route rejects unauthenticated access
    assert client.get("/api/tasks").status_code == 401

    # Update profile name & password
    upd = client.patch(
        "/api/auth/profile",
        headers=auth_headers(token),
        json={
            "name": "Alice Updated",
            "current_password": "password123",
            "new_password": "newpassword456",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Alice Updated"

    # Login with new password succeeds
    relogin = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "newpassword456"},
    )
    assert relogin.status_code == 200


def test_guest_session_is_stable_and_scoped(client: TestClient):
    guest_id = "58b170d6-3714-4fa2-817c-3a013fca3018"
    first = client.post("/api/auth/guest", json={"guest_id": guest_id})
    second = client.post("/api/auth/guest", json={"guest_id": guest_id})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["user"]["id"] == second.json()["user"]["id"]
    assert client.get(
        "/api/tasks",
        headers=auth_headers(first.json()["access_token"]),
    ).json() == []


def test_task_category_overdue_filter_and_recurring_reminder_delivery(client: TestClient):
    token, _ = register_and_login(client, "Secretary User", "secretary@example.com")
    headers = auth_headers(token)

    overdue_due = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    task_res = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "title": "Review database notes",
            "category": "School",
            "priority": "high",
            "due_date": overdue_due,
        },
    )
    assert task_res.status_code == 201, task_res.text
    assert task_res.json()["category"] == "School"
    overdue_res = client.get("/api/tasks?status=overdue", headers=headers)
    assert overdue_res.status_code == 200
    assert [task["id"] for task in overdue_res.json()] == [task_res.json()["id"]]
    assert overdue_res.json()[0]["status"] == "overdue"

    due_now = (datetime.now(timezone.utc) - timedelta(seconds=2)).isoformat()
    recurring_res = client.post(
        "/api/reminders",
        headers=headers,
        json={
            "title": "Study Python",
            "remind_at": due_now,
            "recurrence_rule": "custom",
            "recurrence_interval_days": 2,
            "timezone_name": "UTC",
        },
    )
    assert recurring_res.status_code == 201, recurring_res.text
    original_id = recurring_res.json()["id"]

    assert reminder_scheduler.process_due_reminders() == 1
    assert reminder_scheduler.process_due_reminders() == 0

    reminders = client.get("/api/reminders", headers=headers).json()
    original = next(reminder for reminder in reminders if reminder["id"] == original_id)
    upcoming = next(reminder for reminder in reminders if reminder["id"] != original_id)
    assert original["status"] == "delivered"
    assert upcoming["status"] == "pending"
    assert upcoming["recurrence_rule"] == "custom"
    assert upcoming["recurrence_interval_days"] == 2
    assert datetime.fromisoformat(upcoming["remind_at"].replace("Z", "+00:00")) > datetime.now(timezone.utc)

    snoozed_res = client.post(f"/api/reminders/{original_id}/snooze?minutes=10", headers=headers)
    assert snoozed_res.status_code == 200
    assert snoozed_res.json()["status"] == "pending"
    assert datetime.fromisoformat(snoozed_res.json()["remind_at"].replace("Z", "+00:00")) > datetime.now(timezone.utc)

    completed_res = client.post(f"/api/reminders/{upcoming['id']}/complete", headers=headers)
    assert completed_res.status_code == 200
    assert completed_res.json()["status"] == "completed"


def test_daily_recurrence_preserves_local_wall_time_across_daylight_saving():
    reminder = SimpleNamespace(
        recurrence_anchor_at=datetime(2026, 3, 7, 14, 0),
        remind_at=datetime(2026, 3, 7, 14, 0),
        recurrence_rule="daily",
        recurrence_interval_days=1,
        timezone_name="America/New_York",
    )
    next_at = reminder_scheduler._next_recurring_time(
        reminder,
        datetime(2026, 3, 7, 14, 1),
    )
    assert next_at == datetime(2026, 3, 8, 13, 0)


def test_ai_local_datetime_uses_target_date_timezone_offset():
    due = _parse_ai_datetime(
        "2026-03-08T09:00:00",
        tz_offset_minutes=300,
        timezone_name="America/New_York",
    )
    assert due == datetime(2026, 3, 8, 13, 0)
    with pytest.raises(ValueError, match="daylight-saving transition"):
        _parse_ai_datetime(
            "2026-03-08T02:30:00",
            tz_offset_minutes=300,
            timezone_name="America/New_York",
        )


def test_local_voice_commands_create_recurrence_and_require_completion_confirmation(client: TestClient):
    token, _ = register_and_login(client, "Sharqi User", "sharqi@example.com")
    headers = auth_headers(token)
    fixed_time = "2026-12-15 07:00:00"

    created = client.post(
        "/api/ai/chat",
        headers=headers,
        json={
            "message": "Add a high priority task to complete my AI assignment tomorrow at 10 AM category school",
            "timezone_offset_minutes": 0,
            "timezone_name": "UTC",
            "local_time_iso": fixed_time,
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["tool_executions"][0]["success"] is True
    conversation_id = created.json()["conversation_id"]
    tasks = client.get("/api/tasks", headers=headers).json()
    task = next(item for item in tasks if item["title"] == "complete my AI assignment")
    assert task["category"] == "school"
    assert task["priority"] == "high"
    assert task["due_date"].startswith("2026-12-16T10:00:00")

    briefing = client.post(
        "/api/ai/chat",
        headers=headers,
        json={
            "message": "Hi Sharqi, what is my schedule today?",
            "conversation_id": conversation_id,
            "timezone_name": "UTC",
            "local_time_iso": fixed_time,
        },
    )
    assert briefing.status_code == 200, briefing.text
    assert "Upcoming Deadlines" in briefing.json()["assistant_message"]["content"]

    status_check = client.post(
        "/api/ai/chat",
        headers=headers,
        json={
            "message": "Have you completed my AI assignment?",
            "conversation_id": conversation_id,
            "timezone_name": "UTC",
            "local_time_iso": fixed_time,
        },
    )
    assert status_check.status_code == 200, status_check.text
    assert status_check.json()["tool_executions"][0]["tool_name"] == "get_tasks"
    assert "still pending" in status_check.json()["assistant_message"]["content"]

    not_yet = client.post(
        "/api/ai/chat",
        headers=headers,
        json={
            "message": "Not yet.",
            "conversation_id": conversation_id,
            "timezone_name": "UTC",
            "local_time_iso": fixed_time,
        },
    )
    assert not_yet.status_code == 200
    assert client.get("/api/tasks?status=pending", headers=headers).json()[0]["status"] == "pending"

    status_check_again = client.post(
        "/api/ai/chat",
        headers=headers,
        json={
            "message": "Have you completed my AI assignment?",
            "conversation_id": conversation_id,
            "timezone_name": "UTC",
            "local_time_iso": fixed_time,
        },
    )
    assert status_check_again.status_code == 200
    confirmed = client.post(
        "/api/ai/chat",
        headers=headers,
        json={
            "message": "Yes, completed.",
            "conversation_id": conversation_id,
            "timezone_name": "UTC",
            "local_time_iso": fixed_time,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["tool_executions"][0]["success"] is True
    assert client.get("/api/tasks?status=completed", headers=headers).json()[0]["id"] == task["id"]

    reminder = client.post(
        "/api/ai/chat",
        headers=headers,
        json={
            "message": "Remind me every day at 8 AM to exercise",
            "timezone_offset_minutes": 0,
            "timezone_name": "UTC",
            "local_time_iso": fixed_time,
        },
    )
    assert reminder.status_code == 200, reminder.text
    assert reminder.json()["tool_executions"][0]["success"] is True
    stored_reminders = client.get("/api/reminders?status=pending", headers=headers).json()
    daily = next(item for item in stored_reminders if item["title"] == "exercise")
    assert daily["recurrence_rule"] == "daily"
    assert daily["timezone_name"] == "UTC"


def test_openai_placeholder_is_not_treated_as_a_real_key():
    with patch.dict(os.environ, {"OPENAI_API_KEY": "your_actual_api_key_here"}):
        settings = Settings()
        assert settings.is_openai_configured is False
        assert settings.openai_key_is_placeholder is True
        assert settings.openai_key_is_empty is False


def test_ai_status_reports_missing_placeholder_key(client: TestClient):
    token, _ = register_and_login(client, "Status User", "status@example.com")
    with patch("app.routes.ai.get_settings") as mock_settings:
        mock_settings.return_value = SimpleNamespace(
            is_openai_configured=False,
            openai_model="gpt-4o-mini",
            openai_key_is_empty=False,
        )
        res = client.get("/api/ai/status", headers=auth_headers(token))

    assert res.status_code == 200
    assert res.json()["configured"] is False
    assert res.json()["status"] == "missing"
    assert res.json()["model"] == "gpt-4o-mini"
    assert "placeholder" in res.json()["message"]


def test_task_crud_and_user_isolation(client: TestClient):
    token_a, _ = register_and_login(client, "User A", "a@example.com")
    token_b, _ = register_and_login(client, "User B", "b@example.com")

    # Create tasks for User A
    due = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    t1 = client.post(
        "/api/tasks",
        headers=auth_headers(token_a),
        json={
            "title": "Finish AI assignment",
            "description": "Implement tool calling tests",
            "priority": "high",
            "due_date": due,
        },
    )
    assert t1.status_code == 201
    t1_id = t1.json()["id"]

    t2 = client.post(
        "/api/tasks",
        headers=auth_headers(token_a),
        json={"title": "Buy groceries", "priority": "low"},
    )
    assert t2.status_code == 201

    # Filter & search
    high_only = client.get("/api/tasks?priority=high&search=assignment", headers=auth_headers(token_a))
    assert high_only.status_code == 200
    assert len(high_only.json()) == 1
    assert high_only.json()[0]["id"] == t1_id

    # Complete task
    comp = client.post(f"/api/tasks/{t1_id}/complete", headers=auth_headers(token_a))
    assert comp.status_code == 200
    assert comp.json()["status"] == "completed"
    assert comp.json()["completed_at"] is not None

    # User B cannot see or modify User A's tasks
    b_list = client.get("/api/tasks", headers=auth_headers(token_b))
    assert b_list.status_code == 200
    assert b_list.json() == []

    assert client.get(f"/api/tasks/{t1_id}", headers=auth_headers(token_b)).status_code == 404
    assert client.delete(f"/api/tasks/{t1_id}", headers=auth_headers(token_b)).status_code == 404

    # Delete task as User A
    del_res = client.delete(f"/api/tasks/{t1_id}", headers=auth_headers(token_a))
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True


def test_reminders_scheduler_and_no_duplicates(client: TestClient, test_db_session):
    token, user = register_and_login(client, "Rem User", "rem@example.com")

    past_time = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    future_time = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()

    r_due = client.post(
        "/api/reminders",
        headers=auth_headers(token),
        json={"title": "Take break", "remind_at": past_time},
    )
    assert r_due.status_code == 201
    due_id = r_due.json()["id"]

    r_future = client.post(
        "/api/reminders",
        headers=auth_headers(token),
        json={"title": "Study Python", "remind_at": future_time},
    )
    assert r_future.status_code == 201

    # Trigger APScheduler job twice; should deliver due_id once and never duplicate
    delivered_first = reminder_scheduler.process_due_reminders()
    delivered_second = reminder_scheduler.process_due_reminders()
    assert delivered_first == 1
    assert delivered_second == 0

    # Unacknowledged alert is visible once
    alerts = client.get("/api/reminders/alerts", headers=auth_headers(token))
    assert alerts.status_code == 200
    assert len(alerts.json()) == 1
    assert alerts.json()[0]["id"] == due_id
    assert alerts.json()[0]["status"] == "delivered"

    # Acknowledge alert
    ack = client.post(f"/api/reminders/alerts/{due_id}/ack", headers=auth_headers(token))
    assert ack.status_code == 200
    assert ack.json()["acknowledged"] is True

    # Alerts now empty
    alerts_after = client.get("/api/reminders/alerts", headers=auth_headers(token))
    assert alerts_after.json() == []


def test_calendar_and_analytics(client: TestClient):
    token, _ = register_and_login(client, "Cal User", "cal@example.com")
    now = datetime.now(timezone.utc)
    today_str = now.strftime("%Y-%m-%d")

    t1 = client.post(
        "/api/tasks",
        headers=auth_headers(token),
        json={"title": "Morning standup", "priority": "high", "due_date": now.isoformat()},
    ).json()
    client.post(f"/api/tasks/{t1['id']}/complete", headers=auth_headers(token))

    client.post(
        "/api/reminders",
        headers=auth_headers(token),
        json={"title": "Hydrate", "remind_at": now.isoformat()},
    )

    month_res = client.get(
        f"/api/calendar/month?year={now.year}&month={now.month}&tz_offset_minutes=0",
        headers=auth_headers(token),
    )
    assert month_res.status_code == 200
    assert len(month_res.json()["tasks"]) == 1
    assert len(month_res.json()["reminders"]) == 1

    day_res = client.get(
        f"/api/calendar/day?date={today_str}&tz_offset_minutes=0",
        headers=auth_headers(token),
    )
    assert day_res.status_code == 200
    assert len(day_res.json()["tasks"]) == 1

    analytics = client.get("/api/analytics/overview?tz_offset_minutes=0", headers=auth_headers(token))
    assert analytics.status_code == 200
    ov = analytics.json()
    assert ov["total_tasks"] == 1
    assert ov["completed_tasks"] == 1
    assert ov["completion_percentage"] == 100.0


def test_calendar_day_bounds_follow_timezone_dst():
    spring_start, spring_end = _utc_day_bounds(
        date(2025, 3, 9), timezone_name="America/New_York"
    )
    fall_start, fall_end = _utc_day_bounds(
        date(2025, 11, 2), timezone_name="America/New_York"
    )

    assert spring_start == datetime(2025, 3, 9, 5)
    assert spring_end == datetime(2025, 3, 10, 4)
    assert fall_start == datetime(2025, 11, 2, 4)
    assert fall_end == datetime(2025, 11, 3, 5)


def test_audio_transcription_uses_configured_provider(monkeypatch):
    received = {}

    def create_transcription(**kwargs):
        received.update(kwargs)
        return SimpleNamespace(text="Add a task to study biology.")

    fake_client = SimpleNamespace(
        audio=SimpleNamespace(
            transcriptions=SimpleNamespace(create=create_transcription)
        )
    )
    monkeypatch.setattr(
        "app.ai.assistant.get_settings",
        lambda: SimpleNamespace(active_provider="openai"),
    )
    monkeypatch.setattr(
        "app.ai.assistant._build_client",
        lambda: (fake_client, "gpt-4o-mini"),
    )

    text = transcribe_audio(b"sample audio", "voice.webm", "audio/webm")

    assert text == "Add a task to study biology."
    assert received["model"] == "whisper-1"
    assert received["file"] == ("voice.webm", b"sample audio", "audio/webm")


def test_audio_transcription_uses_local_provider(monkeypatch):
    received = {}

    def transcribe_local(audio_data):
        received["audio_data"] = audio_data
        return "local transcription"

    monkeypatch.setattr("app.ai.assistant._transcribe_local_audio", transcribe_local)
    monkeypatch.setattr(
        "app.ai.assistant.get_settings",
        lambda: SimpleNamespace(active_provider="local"),
    )

    text = transcribe_audio(b"sample audio", "voice.webm", "audio/webm")

    assert text == "local transcription"
    assert received["audio_data"] == b"sample audio"


def test_voice_transcription_endpoint_accepts_recording(client: TestClient, monkeypatch):
    token, _ = register_and_login(client, "Voice User", "voice@example.com")
    received = {}

    def transcribe(audio_data, filename, content_type):
        received.update(
            audio_data=audio_data,
            filename=filename,
            content_type=content_type,
        )
        return "Add a task to study biology."

    monkeypatch.setattr("app.routes.ai.transcribe_audio", transcribe)
    response = client.post(
        "/api/ai/transcribe",
        headers=auth_headers(token),
        files={"file": ("voice-command.webm", b"sample audio", "audio/webm")},
    )

    assert response.status_code == 200
    assert response.json() == {"text": "Add a task to study biology."}
    assert received == {
        "audio_data": b"sample audio",
        "filename": "voice-command.webm",
        "content_type": "audio/webm",
    }


def test_live_transcription_stream_returns_partial_and_final_text(client: TestClient, monkeypatch):
    token, _ = register_and_login(client, "Live Voice User", "live-voice@example.com")

    class FakeRecognizer:
        def __init__(self, model, sample_rate):
            assert sample_rate == 16000
            self.chunk_count = 0

        def AcceptWaveform(self, audio_chunk):
            assert audio_chunk
            self.chunk_count += 1
            return self.chunk_count == 1

        def PartialResult(self):
            return json.dumps({"partial": "python"})

        def Result(self):
            return json.dumps({"text": "study"})

        def FinalResult(self):
            return json.dumps({"text": "python tomorrow"})

    monkeypatch.setattr("app.routes.ai._load_vosk_model", lambda language: object())
    monkeypatch.setattr("vosk.KaldiRecognizer", FakeRecognizer)

    with client.websocket_connect("/api/ai/transcribe/stream") as websocket:
        websocket.send_json({"token": token})
        websocket.send_json({"language": "en-US", "sample_rate": 16000, "mode": "command"})
        assert websocket.receive_json() == {"type": "ready"}
        websocket.send_bytes(b"\x00\x00" * 64)
        assert websocket.receive_json() == {
            "type": "partial",
            "text": "study",
            "final_segment": True,
        }
        websocket.send_bytes(b"\x00\x00" * 64)
        assert websocket.receive_json() == {
            "type": "partial",
            "text": "study python",
            "final_segment": False,
        }
        websocket.send_json({"type": "stop"})
        assert websocket.receive_json() == {
            "type": "final",
            "text": "study python tomorrow",
            "message": "",
        }


def test_live_transcription_stream_rejects_unsupported_language(client: TestClient):
    token, _ = register_and_login(client, "Language User", "language@example.com")

    with client.websocket_connect("/api/ai/transcribe/stream") as websocket:
        websocket.send_json({"token": token})
        websocket.send_json({"language": "it-IT", "sample_rate": 16000, "mode": "command"})
        assert websocket.receive_json() == {
            "type": "error",
            "message": "Unsupported language. Choose English, French, or German.",
        }


def test_ai_tool_validation_and_chat_loop(client: TestClient, test_db_session):
    token, user_dict = register_and_login(client, "AI User", "ai@example.com")
    user_id = user_dict["id"]

    # Direct tool validation & execution test
    db = test_db_session()
    try:
        # Invalid tool args rejected cleanly
        _, ok_bad, res_bad = execute_tool_call(db, user_id, "add_task", json.dumps({"title": "   "}))
        assert ok_bad is False
        assert res_bad["success"] is False

        # Valid add_task
        _, ok_add, res_add = execute_tool_call(
            db,
            user_id,
            "add_task",
            json.dumps({"title": "Study ML", "priority": "high", "due_date": "2026-12-15"}),
        )
        assert ok_add is True
        task_id = res_add["task"]["id"]

        # Valid create_reminder
        _, ok_rem, res_rem = execute_tool_call(
            db,
            user_id,
            "create_reminder",
            json.dumps({"title": "Evening review", "remind_at": "2026-12-15T21:00:00"}),
        )
        assert ok_rem is True
        rem_id = res_rem["reminder"]["id"]

        # Complete and delete
        _, ok_comp, _ = execute_tool_call(db, user_id, "complete_task", json.dumps({"task_id": task_id}))
        assert ok_comp is True
        _, ok_sched, res_sched = execute_tool_call(db, user_id, "get_daily_schedule", json.dumps({"date": "2026-12-15"}))
        assert ok_sched is True
        assert len(res_sched["tasks_due"]) == 1
        assert len(res_sched["reminders"]) == 1

        _, ok_del_r, _ = execute_tool_call(db, user_id, "delete_reminder", json.dumps({"reminder_id": rem_id}))
        assert ok_del_r is True
        _, ok_del_t, _ = execute_tool_call(db, user_id, "delete_task", json.dumps({"task_id": task_id}))
        assert ok_del_t is True
    finally:
        db.close()

    # Without OpenAI API key, chat returns honest 503 error
    with patch("app.ai.assistant.get_settings") as mock_settings:
        mock_settings.return_value = SimpleNamespace(
            is_openai_configured=False,
            openai_api_key="",
            openai_key_is_empty=True,
            openai_model="gpt-4o-mini",
            openai_base_url="",
        )
        unconf = client.post(
            "/api/ai/chat",
            headers=auth_headers(token),
            json={"message": "Hello"},
        )
        assert unconf.status_code == 503

    # Mocked OpenAI tool calling end-to-end chat flow
    tc = SimpleNamespace(
        id="call_1",
        function=SimpleNamespace(
            name="add_task",
            arguments=json.dumps({"title": "Complete AI assignment", "priority": "high"}),
        ),
    )
    first_resp = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))])
    second_resp = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content="I added the high-priority task **Complete AI assignment**.",
                    tool_calls=None,
                )
            )
        ]
    )

    with patch("app.ai.assistant._build_client") as mock_client_builder:
        mock_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=lambda **kwargs: first_resp if len(kwargs["messages"]) == 2 else second_resp)
            )
        )
        mock_client_builder.return_value = (mock_client, "gpt-4o-mini")

        chat_res = client.post(
            "/api/ai/chat",
            headers=auth_headers(token),
            json={"message": "Add a high priority task to complete AI assignment"},
        )
        assert chat_res.status_code == 200, chat_res.text
        body = chat_res.json()
        assert len(body["tool_executions"]) == 1
        assert body["tool_executions"][0]["tool_name"] == "add_task"
        assert body["tool_executions"][0]["success"] is True

    # Confirm task actually exists in SQLite for this user
    tasks_list = client.get("/api/tasks", headers=auth_headers(token)).json()
    assert len(tasks_list) == 1
    assert tasks_list[0]["title"] == "Complete AI assignment"


def test_multiprovider_auto_selection_and_configure_endpoint(client: TestClient):
    with patch.dict(
        os.environ,
        {
            "AI_PROVIDER": "auto",
            "GEMINI_API_KEY": "AIzaRealLookingTestKey1234567890",
            "OPENAI_API_KEY": "your_actual_api_key_here",
        },
        clear=False,
    ):
        s = Settings()
        assert s.active_provider == "gemini"
        assert s.is_ai_configured is True
        assert s.active_model == "gemini-3.8-flash"

    token, _ = register_and_login(client, "Config User", "cfg@example.com")

    # Placeholder key rejected on /api/ai/configure
    bad_res = client.post(
        "/api/ai/configure",
        headers=auth_headers(token),
        json={"provider": "gemini", "api_key": "your_gemini_api_key_here"},
    )
    assert bad_res.status_code == 400

    # Ollama configure works without an API key (mocking update_env_values & verify)
    with patch("app.routes.ai.update_env_values") as mock_save, patch(
        "app.routes.ai.verify_ai_connection",
        return_value=(True, "Connected and verified with Ollama (Local, No API Key) (llama3.2:3b)."),
    ), patch("app.routes.ai.get_settings") as mock_get:
        mock_get.return_value = SimpleNamespace(
            active_provider="ollama",
            active_provider_label="Ollama (Local, No API Key)",
            active_model="llama3.2:3b",
            is_ai_configured=True,
            ai_key_is_empty=False,
        )
        ok_res = client.post(
            "/api/ai/configure",
            headers=auth_headers(token),
            json={"provider": "ollama", "model": "llama3.2:3b"},
        )
    assert ok_res.status_code == 200
    assert ok_res.json()["configured"] is True
    assert ok_res.json()["provider"] == "ollama"
    mock_save.assert_called_once()


def test_builtin_local_agent_executes_tasks_reminders_and_plan_day(client: TestClient):
    token, _ = register_and_login(client, "Local Agent User", "local@example.com")

    status_res = client.get("/api/ai/status", headers=auth_headers(token))
    assert status_res.status_code == 200
    assert status_res.json()["configured"] is True
    assert status_res.json()["provider"] == "local"
    assert status_res.json()["status"] == "ready"

    # Add task via natural language chat
    add_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(token),
        json={"message": "Add a high priority task to complete my AI assignment tomorrow"},
    )
    assert add_res.status_code == 200, add_res.text
    add_body = add_res.json()
    assert add_body["model_used"] == "smart-local-agent"
    assert add_body["tool_executions"][0]["tool_name"] == "add_task"
    assert add_body["tool_executions"][0]["success"] is True

    spoken_task_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(token),
        json={
            "message": "I have to finish my science homework tomorrow",
            "timezone_name": "UTC",
            "timezone_offset_minutes": 0,
            "local_time_iso": "2026-12-15T07:00:00",
        },
    )
    assert spoken_task_res.status_code == 200, spoken_task_res.text
    assert spoken_task_res.json()["tool_executions"][0]["tool_name"] == "add_task"
    assert spoken_task_res.json()["tool_executions"][0]["success"] is True
    created_tasks = client.get("/api/tasks", headers=auth_headers(token)).json()
    assert any(task["title"] == "finish my science homework" for task in created_tasks)

    unclear_speech_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(token),
        json={"message": "air that does to finish it a they're doing"},
    )
    assert unclear_speech_res.status_code == 200, unclear_speech_res.text
    assert unclear_speech_res.json()["tool_executions"] == []
    assert unclear_speech_res.json()["assistant_message"]["content"] == (
        "I didn’t catch what you want me to do. Please repeat the task or reminder."
    )

    # Add reminder via natural language chat
    rem_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(token),
        json={"message": "Remind me to study Python at 9 PM"},
    )
    assert rem_res.status_code == 200, rem_res.text
    assert rem_res.json()["tool_executions"][0]["tool_name"] == "create_reminder"
    assert rem_res.json()["tool_executions"][0]["success"] is True

    # Accept spoken/article-style reminder commands without falling back to the help text
    spoken_rem_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(token),
        json={
            "message": "Add the reminder at 21:25 title assignment",
            "timezone_name": "UTC",
            "timezone_offset_minutes": 0,
            "local_time_iso": "2026-12-15T19:00:00",
        },
    )
    assert spoken_rem_res.status_code == 200, spoken_rem_res.text
    assert spoken_rem_res.json()["tool_executions"][0]["tool_name"] == "create_reminder"
    assert spoken_rem_res.json()["tool_executions"][0]["success"] is True
    stored_reminders = client.get("/api/reminders", headers=auth_headers(token)).json()
    assert any(
        reminder["title"] == "assignment" and "T21:25:00" in reminder["remind_at"]
        for reminder in stored_reminders
    )

    # List pending tasks
    list_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(token),
        json={"message": "What tasks do I have pending?"},
    )
    assert list_res.status_code == 200
    assert "complete my AI assignment" in list_res.json()["assistant_message"]["content"]

    # Complete task by name
    comp_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(token),
        json={"message": "Complete my AI assignment"},
    )
    assert comp_res.status_code == 200
    assert any(t["tool_name"] == "complete_task" and t["success"] for t in comp_res.json()["tool_executions"])

    # Plan day works without external API key
    plan_res = client.post(
        "/api/calendar/plan-day",
        headers=auth_headers(token),
        json={"date": "2026-12-16", "timezone_offset_minutes": 0},
    )
    assert plan_res.status_code == 200
    assert plan_res.json()["model_used"] == "smart-local-agent"
    assert len(plan_res.json()["blocks"]) >= 1
