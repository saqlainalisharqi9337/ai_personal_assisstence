"""SQLite database engine, session management, and declarative base."""

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings

settings = get_settings()

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    """Ensure SQLite enforces foreign key constraints on every connection."""
    if settings.database_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def get_db():
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables if they do not exist and apply lightweight column migrations."""
    # Import models so metadata is registered before create_all
    from app.models import conversation, reminder, task, user  # noqa: F401

    Base.metadata.create_all(bind=engine)
    if settings.database_url.startswith("sqlite"):
        with engine.begin() as conn:
            cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(tasks)")).fetchall()
            }
            if cols and "notified_at" not in cols:
                conn.execute(text("ALTER TABLE tasks ADD COLUMN notified_at DATETIME"))
            if cols and "category" not in cols:
                conn.execute(text("ALTER TABLE tasks ADD COLUMN category VARCHAR(80)"))

            reminder_cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(reminders)")).fetchall()
            }
            reminder_migrations = {
                "recurrence_rule": "VARCHAR(20) NOT NULL DEFAULT 'none'",
                "recurrence_interval_days": "INTEGER NOT NULL DEFAULT 1",
                "timezone_name": "VARCHAR(64) NOT NULL DEFAULT 'UTC'",
                "recurrence_anchor_at": "DATETIME",
            }
            for column, definition in reminder_migrations.items():
                if reminder_cols and column not in reminder_cols:
                    conn.execute(
                        text(f"ALTER TABLE reminders ADD COLUMN {column} {definition}")
                    )
