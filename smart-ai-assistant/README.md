# Smart AI Assistant

A full-stack, AI-powered personal productivity assistant built with **React + Vite + Tailwind CSS**, **FastAPI**, **SQLite + SQLAlchemy**, **APScheduler**, and **OpenAI Function Calling**.

---

## Key Features

- **SHARQI AI Chatbot with provider-backed tool calling**
  - Natural-language task creation, completion, listing, updating, and deletion (`add_task`, `get_tasks`, `complete_task`, `update_task`, `delete_task`)
  - Natural-language reminder creation, listing, and deletion (`create_reminder`, `get_reminders`, `delete_reminder`)
  - Daily schedule lookup (`get_daily_schedule`)
  - Strict Pydantic validation of all AI tool arguments and verified execution badges
  - Multi-conversation persistence, clear conversation, and Markdown response formatting
- **Opt-in SHARQI Voice Assistant**
  - Local Vosk wake-word detection for “Hi” while enabled
  - Automatic greeting and command microphone activation, with manual microphone fallback
  - Live editable English, French, or German transcription, explicit command submission, friendly text-to-speech, mute, and listening/processing indicators
- **Dashboard & Productivity Analytics**
  - Personalized greeting, live clock, and real-time KPI cards
  - 14-day tasks completed vs. created chart, weekly productivity bars, monthly completion trend, and priority breakdown
  - Today's schedule, upcoming reminders, and recent activity feed
- **Task & Reminder Management**
  - Full CRUD, optional categories, priority levels (`low`, `medium`, `high`), due dates/times, overdue filtering, and completion history
  - Persistent one-time, daily, weekly, and custom N-day reminders stored in the existing SQLite database
  - Background delivery via **APScheduler** (10-second polling, atomic duplicate protection, offline catch-up, local-time recurrence)
  - Real-time Server-Sent Events (SSE) in-app toast alerts and browser Notification API alerts
  - Optional reminder sound and voice announcements, snooze, complete, edit, and delete
- **SHARQI Daily Briefing & Follow-up**
  - Voice or chat briefing includes overdue work, today's tasks and reminders, upcoming seven-day deadlines, and priority order
  - Task completion questions check current database status; only explicit commands or confirmation update completion
- **Calendar & AI Daily Planner**
  - Interactive monthly calendar showing tasks and reminders per date
  - Selected-day schedule view and **AI Plan Day** generator creating prioritized time-blocked schedules
- **Voice Assistant**
  - Manual voice commands use the configured provider for speech-to-text; OpenAI uses Whisper, while optional wake-word detection remains local Vosk; browser `speechSynthesis` for spoken replies
  - Available globally from the Topbar and directly inside AI Chat
- **Security & User Isolation**
  - JWT authentication, `scrypt` password hashing, strict user ownership on every database query, environment-only API keys, and sliding-window rate limiting
  - Dark Navy & Blue SaaS theme with Light/Dark mode toggle and responsive collapsible sidebar

---

## Project Structure

```text
smart-ai-assistant/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entry point & lifespan scheduler
│   │   ├── config.py            # Environment configuration
│   │   ├── database.py          # SQLite engine & SQLAlchemy Base
│   │   ├── models/              # User, Task, Reminder, Conversation, Message
│   │   ├── schemas/             # Pydantic validation & UTC serializers
│   │   ├── routes/              # Auth, Tasks, Reminders, Calendar, AI, Analytics
│   │   ├── services/            # Business logic with strict user isolation
│   │   ├── ai/                  # OpenAI client, tool schemas, & executor
│   │   ├── scheduler/           # APScheduler job & SSE broadcaster
│   │   └── utils/               # Password hashing, JWT, rate limiter, time helpers
│   ├── tests/
│   │   └── test_app.py          # Backend integration tests
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/          # Sidebar, Topbar, Modals, Toasts, Voice modal
│   │   ├── context/             # Auth, Theme, and Notification (SSE) providers
│   │   ├── hooks/               # Local streaming voice and wake-word hooks
│   │   ├── layouts/             # Responsive dashboard shell
│   │   ├── pages/               # Auth, Dashboard, Chat, Tasks, Reminders, Calendar, Analytics, Settings
│   │   ├── services/            # REST API client
│   │   └── utils/               # Timezone & date formatting helpers
│   ├── index.html
│   └── package.json
├── .gitignore
└── README.md
```

---

## Setup & Installation

### 1. Backend Setup

```bash
cd smart-ai-assistant/backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

The backend `.env` file uses safe placeholders. If you need to create it:

```bash
# Windows PowerShell:
Copy-Item .env.example .env
# macOS/Linux:
cp .env.example .env
```

Edit `backend/.env` and configure:
- `JWT_SECRET_KEY`: Set a strong random secret string for stable sessions across restarts.
- `AI_PROVIDER`: `auto` selects a configured provider or built-in local mode. Choose `openai` to use OpenAI.
- `OPENAI_API_KEY`: Required when `AI_PROVIDER=openai`; keep it only in `backend/.env` or configure through Settings.
- `OPENAI_MODEL`: Defaults to `gpt-4o-mini`.
- `DATABASE_URL`: Defaults to the existing `backend/smart_assistant.db`; keep the same URL to preserve your existing data.
- `SHARQI_VOSK_MODEL_PATH`: Optional path to a pre-downloaded English Vosk model. Otherwise the selected small Vosk model downloads on first use and is cached under the user's home directory.

Start the backend server:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive API docs will be available at `http://127.0.0.1:8000/docs`.

### 2. Frontend Setup

```bash
cd smart-ai-assistant/frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Vite proxies `/api/*` requests directly to `http://127.0.0.1:8000`. Keep the backend running for API calls, scheduled delivery, and catch-up after downtime.

Existing SQLite databases are upgraded additively at backend startup: task categories and reminder recurrence/timezone fields are added without replacing task or reminder records.

---

## Running Tests

### Backend Tests (`pytest`)

```bash
cd smart-ai-assistant/backend
pytest -v
```

### Frontend Production Build Check

```bash
cd smart-ai-assistant/frontend
npm run build
```

---

## Notes on AI Configuration

- When using the built-in local provider, task/reminder commands and daily briefings are handled against the real database without a fake success response. External providers use the existing server-side tool-calling integration.
- For OpenAI, set `AI_PROVIDER=openai`, `OPENAI_API_KEY`, and optionally `OPENAI_MODEL=gpt-4o-mini`. API keys are never sent to the frontend.
- Never commit `.env` or expose `OPENAI_API_KEY` in frontend code.
- In development mode, the app opens a browser-scoped guest workspace without showing the sign-in or registration page. Guest sessions are disabled outside `ENVIRONMENT=development`.

## Voice and Reminder Limitations

- Wake-word listening is off until explicitly enabled. SHARQI requests microphone permission and shows its listening state; disabling wake-word listening stops capture.
- Wake-word detection uses the local Vosk model through an authenticated WebSocket, not browser speech recognition. It requires an open, foreground tab and microphone permission; browsers or operating systems may suspend background tabs. Audio is streamed to the configured SHARQI backend for local processing and is not stored or sent to a cloud transcription provider.
- Manual voice input records audio in the browser and submits it to the configured transcription provider when you stop recording. Select OpenAI in Settings to use Whisper, which can better handle varied pronunciation than the small local Vosk model. Recordings are sent to the configured provider and are not persisted by the backend. Microphone permission and browser MediaRecorder support are required.
- Browser notifications require permission and the page to be open. The backend scheduler persists reminders and runs while the backend process is running; it checks every 10 seconds, so delivery is not an OS-level alarm if the computer or server is off. Missed reminders are caught up when the backend starts again.
- Recurrence stores an IANA timezone and preserves the local clock time across daylight-saving changes. The browser provides its current timezone; travel or timezone-setting changes may require editing an existing recurring reminder.
