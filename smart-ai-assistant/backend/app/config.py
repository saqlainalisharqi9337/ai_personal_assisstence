"""Application configuration loaded from environment variables."""

from functools import lru_cache
import os
import secrets
from pathlib import Path
from typing import Any
from dotenv import dotenv_values, load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

# Load .env if present; never override explicitly set process env vars
load_dotenv(dotenv_path=ENV_PATH, override=False)
FILE_ENV_VALUES: dict[str, str | None] = dotenv_values(ENV_PATH)

_EPHEMERAL_SECRET = secrets.token_urlsafe(48)

AI_PROVIDERS: dict[str, dict[str, Any]] = {
    "local": {
        "label": "Built-in Smart Agent",
        "env_key": None,
        "model_env": "LOCAL_MODEL",
        "default_model": "smart-local-agent",
        "default_base_url": "",
        "requires_key": False,
    },
    "gemini": {
        "label": "Google Gemini (Free Tier)",
        "env_key": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
        "default_model": "gemini-3.8-flash",
        "default_base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "requires_key": True,
    },
    "groq": {
        "label": "Groq (Free Tier)",
        "env_key": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
        "default_model": "llama-3.3-70b-versatile",
        "default_base_url": "https://api.groq.com/openai/v1",
        "requires_key": True,
    },
    "ollama": {
        "label": "Ollama (Local, No API Key)",
        "env_key": None,
        "model_env": "OLLAMA_MODEL",
        "default_model": "llama3.2:3b",
        "default_base_url": "http://127.0.0.1:11434/v1",
        "requires_key": False,
    },
    "openai": {
        "label": "OpenAI",
        "env_key": "OPENAI_API_KEY",
        "model_env": "OPENAI_MODEL",
        "default_model": "gpt-4o-mini",
        "default_base_url": "",
        "requires_key": True,
    },
}


def _is_placeholder_key(key: str) -> bool:
    cleaned = key.strip()
    if not cleaned:
        return True
    lowered = cleaned.lower()
    placeholder_prefixes = (
        "your-",
        "your_",
        "sk-your",
        "aiza-your",
        "gsk_your",
        "replace-",
        "changeme",
        "your actual",
    )
    return lowered.startswith(placeholder_prefixes)


def _is_placeholder_openai_key(key: str) -> bool:
    return _is_placeholder_key(key)


def _resolve_env_value(name: str, default: str = "") -> str:
    process_val = os.getenv(name, "").strip()
    file_val = str(FILE_ENV_VALUES.get(name) or "").strip()
    if not _is_placeholder_key(process_val):
        return process_val
    if not _is_placeholder_key(file_val):
        return file_val
    return process_val or file_val or default


def update_env_values(updates: dict[str, str]) -> None:
    """Persist key=value updates to backend/.env and reload in-process settings."""
    existing_lines = (
        ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.is_file() else []
    )
    remaining = dict(updates)
    new_lines: list[str] = []

    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in line:
            key = line.split("=", 1)[0].strip()
            if key in remaining:
                new_lines.append(f"{key}={remaining.pop(key)}")
                continue
        new_lines.append(line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    for key, val in updates.items():
        os.environ[key] = val
    reload_settings()


def reload_settings() -> "Settings":
    """Reload .env values from disk and reset cached Settings."""
    global FILE_ENV_VALUES
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    FILE_ENV_VALUES = dotenv_values(ENV_PATH)
    get_settings.cache_clear()
    return get_settings()


class Settings:
    """Centralized application configuration."""

    def __init__(self) -> None:
        self.app_name: str = os.getenv("APP_NAME", "Smart AI Assistant")
        self.environment: str = os.getenv("ENVIRONMENT", "development")
        self.debug: bool = os.getenv("DEBUG", "false").lower() in ("1", "true", "yes")

        default_db = f"sqlite:///{(BASE_DIR / 'smart_assistant.db').as_posix()}"
        self.database_url: str = os.getenv("DATABASE_URL", default_db)

        raw_secret = os.getenv("JWT_SECRET_KEY", "").strip()
        if not raw_secret or raw_secret.startswith("change-this"):
            # Safe ephemeral key per run if user hasn't configured one yet
            self.jwt_secret_key = _EPHEMERAL_SECRET
            self.using_ephemeral_jwt_secret = True
        else:
            self.jwt_secret_key = raw_secret
            self.using_ephemeral_jwt_secret = False

        self.jwt_algorithm: str = os.getenv("JWT_ALGORITHM", "HS256")
        self.jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

        self.openai_api_key: str = _resolve_env_value("OPENAI_API_KEY")
        self.openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
        self.openai_base_url: str = os.getenv("OPENAI_BASE_URL", "").strip()

        self.gemini_api_key: str = _resolve_env_value("GEMINI_API_KEY")
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"

        self.groq_api_key: str = _resolve_env_value("GROQ_API_KEY")
        self.groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip() or "llama-3.3-70b-versatile"

        self.ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1").strip() or "http://127.0.0.1:11434/v1"
        self.ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b").strip() or "llama3.2:3b"

        raw_provider = (os.getenv("AI_PROVIDER") or str(FILE_ENV_VALUES.get("AI_PROVIDER") or "auto")).strip().lower()
        self.configured_provider: str = raw_provider if raw_provider in (*AI_PROVIDERS.keys(), "auto") else "auto"
        self.active_provider: str = self._select_active_provider()

        raw_origins = os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        )
        self.cors_origins: list[str] = [
            origin.strip() for origin in raw_origins.split(",") if origin.strip()
        ]

        self.rate_limit_requests: int = int(os.getenv("RATE_LIMIT_REQUESTS", "120"))
        self.rate_limit_window_seconds: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
        self.ai_rate_limit_requests: int = int(os.getenv("AI_RATE_LIMIT_REQUESTS", "25"))
        self.ai_rate_limit_window_seconds: int = int(os.getenv("AI_RATE_LIMIT_WINDOW_SECONDS", "60"))

    def _provider_key(self, provider: str) -> str:
        mapping = {
            "local": "local",
            "gemini": self.gemini_api_key,
            "groq": self.groq_api_key,
            "openai": self.openai_api_key,
            "ollama": "ollama",
        }
        return mapping.get(provider, "")

    def _select_active_provider(self) -> str:
        if self.configured_provider in AI_PROVIDERS:
            return self.configured_provider
        for candidate in ("gemini", "groq", "openai"):
            if not _is_placeholder_key(self._provider_key(candidate)):
                return candidate
        return "local"

    @property
    def active_provider_label(self) -> str:
        return str(AI_PROVIDERS[self.active_provider]["label"])

    @property
    def active_api_key(self) -> str:
        return self._provider_key(self.active_provider)

    @property
    def active_model(self) -> str:
        mapping = {
            "local": "smart-local-agent",
            "gemini": self.gemini_model,
            "groq": self.groq_model,
            "ollama": self.ollama_model,
            "openai": self.openai_model,
        }
        return mapping[self.active_provider]

    @property
    def active_base_url(self) -> str:
        if self.active_provider == "ollama":
            return self.ollama_base_url
        if self.active_provider == "openai":
            return self.openai_base_url
        return str(AI_PROVIDERS[self.active_provider]["default_base_url"])

    @property
    def ai_requires_key(self) -> bool:
        return bool(AI_PROVIDERS[self.active_provider]["requires_key"])

    @property
    def ai_key_is_empty(self) -> bool:
        if not self.ai_requires_key:
            return False
        return not self.active_api_key.strip()

    @property
    def ai_key_is_placeholder(self) -> bool:
        if not self.ai_requires_key:
            return False
        return _is_placeholder_key(self.active_api_key) and not self.ai_key_is_empty

    @property
    def is_ai_configured(self) -> bool:
        """Return True when the active AI provider is ready to make API calls."""
        if not self.ai_requires_key:
            return True
        return not self.ai_key_is_empty and not self.ai_key_is_placeholder

    @property
    def is_openai_configured(self) -> bool:
        """Return True when a non-placeholder OpenAI API key is set."""
        return not self.openai_key_is_empty and not self.openai_key_is_placeholder

    @property
    def openai_key_is_empty(self) -> bool:
        return not self.openai_api_key.strip()

    @property
    def openai_key_is_placeholder(self) -> bool:
        return _is_placeholder_openai_key(self.openai_api_key) and not self.openai_key_is_empty


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
