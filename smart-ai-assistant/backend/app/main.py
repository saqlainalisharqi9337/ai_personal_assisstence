"""FastAPI application entry point with lifespan-managed DB init and APScheduler."""

from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.ai.assistant import _build_client
from app.config import ENV_PATH, get_settings
from app.database import init_db
from app.routes import ai, analytics, auth, calendar, health, reminders, tasks
from app.scheduler.reminder_scheduler import scheduler_manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize SQLite tables and start APScheduler on boot; shut down cleanly."""
    settings = get_settings()
    client_initialized = False
    try:
        _build_client()
        client_initialized = True
    except HTTPException:
        pass
    logger.info(
        "AI diagnostics: cwd=%s env_file=%s env_file_exists=%s provider=%s model=%s "
        "key_detected=%s key_empty=%s key_placeholder=%s client_initialized=%s",
        os.getcwd(),
        ENV_PATH,
        ENV_PATH.is_file(),
        settings.active_provider,
        settings.active_model,
        bool(settings.active_api_key),
        settings.ai_key_is_empty,
        settings.ai_key_is_placeholder,
        client_initialized,
    )
    if settings.using_ephemeral_jwt_secret:
        logger.warning(
            "JWT_SECRET_KEY is not set in .env; using an ephemeral secret for this run."
        )
    if not settings.is_ai_configured:
        logger.warning(
            "AI provider (%s) is not configured. AI endpoints will return 503 until configured.",
            settings.active_provider,
        )
    init_db()
    scheduler_manager.start()
    try:
        yield
    finally:
        scheduler_manager.shutdown()


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Smart AI Personal Assistant REST API with OpenAI tool calling and APScheduler.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(tasks.router)
app.include_router(reminders.router)
app.include_router(calendar.router)
app.include_router(ai.router)
app.include_router(analytics.router)

FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
