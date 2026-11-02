from __future__ import annotations

from collections.abc import Generator

from sqlmodel import Session, SQLModel, create_engine

from backend.app.core.config import get_settings

settings = get_settings()
engine = create_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=3600,
)


def init_db() -> None:
    try:
        SQLModel.metadata.create_all(engine)
        _ensure_schema_patches()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "Could not connect to MySQL. Create the careerpilot database and set "
            "MYSQL_USER / MYSQL_PASSWORD / MYSQL_DATABASE in .env. "
            "Example: CREATE DATABASE careerpilot CHARACTER SET utf8mb4;"
        ) from exc


def _ensure_schema_patches() -> None:
    """Add columns/tables that create_all will not alter on existing installs."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        if "profiles" in tables:
            columns = {col["name"] for col in inspector.get_columns("profiles")}
            if "application_defaults" not in columns:
                conn.execute(text("ALTER TABLE profiles ADD COLUMN application_defaults JSON NULL"))
                conn.execute(
                    text("UPDATE profiles SET application_defaults = CAST('{}' AS JSON) WHERE application_defaults IS NULL")
                )

def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
