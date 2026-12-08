"""
Database configuration and automatic initialization via SQLAlchemy.

Supports:
  - Local SQLite (zero-setup development)
  - Cloud PostgreSQL (Neon / Supabase via DATABASE_URL with SSL & serverless pooling)
"""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from typing import Generator

from app.config import settings

_db_url = settings.database_url
_is_sqlite = _db_url.startswith("sqlite")

if _is_sqlite:
    engine = create_engine(
        _db_url,
        connect_args={"check_same_thread": False},
        echo=False,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        """Ensure SQLite enforces ON DELETE CASCADE and foreign key integrity."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
else:
    # Cloud PostgreSQL (Neon / Supabase) with serverless-safe pre-ping & connection recycling
    _pg_connect_args = {}
    if "sslmode=" not in _db_url and "localhost" not in _db_url and "127.0.0.1" not in _db_url:
        _pg_connect_args["sslmode"] = "require"

    engine = create_engine(
        _db_url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=10,
        connect_args=_pg_connect_args,
        echo=False,
    )


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_user_otp_columns() -> None:
    """Idempotently add OTP verification columns to existing `users` tables (SQLite & PostgreSQL)."""
    url_str = str(engine.url)
    if url_str.startswith("sqlite"):
        with engine.begin() as conn:
            cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(users)").fetchall()}
            if "phone_number" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN phone_number VARCHAR(32)")
                conn.exec_driver_sql(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_phone_number ON users (phone_number) "
                    "WHERE phone_number IS NOT NULL"
                )
            if "email_verified" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
            if "phone_verified" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN phone_verified INTEGER NOT NULL DEFAULT 0")
    elif url_str.startswith("postgresql"):
        with engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_number VARCHAR(32)")
            conn.exec_driver_sql(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified INTEGER NOT NULL DEFAULT 0"
            )
            conn.exec_driver_sql(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_verified INTEGER NOT NULL DEFAULT 0"
            )


def init_db() -> None:
    """Create all required tables, default local user, and seed local model registry."""
    from app.models import tables  # noqa: F401
    from app.services.auth_service import ensure_default_local_user
    from app.services.mlops_service import seed_baseline_model_versions

    settings.ensure_directories()
    Base.metadata.create_all(bind=engine)
    _ensure_user_otp_columns()

    db = SessionLocal()
    try:
        ensure_default_local_user(db)
        seed_baseline_model_versions(db)
    finally:
        db.close()
