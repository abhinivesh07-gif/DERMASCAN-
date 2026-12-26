"""
Database configuration and automatic initialization via SQLAlchemy.

Supports:
  - Local SQLite (zero-setup development)
  - Cloud PostgreSQL (Neon / Supabase via DATABASE_URL with SSL & serverless pooling)
"""

from datetime import datetime, timedelta, timezone
import os
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from typing import Generator

from app.config import settings

_db_url = settings.database_url
_is_sqlite = _db_url.startswith("sqlite")

if _is_sqlite:
    engine = create_engine(
        _db_url,
        connect_args={"check_same_thread": False, "timeout": 15},
        echo=False,
    )

    @event.listens_for(engine, "connect")
    def _configure_sqlite_pragmas(dbapi_connection, _connection_record):
        """Ensure SQLite enforces foreign keys and WAL concurrency for multi-user access."""
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
            except Exception:
                pass
        finally:
            cursor.close()
else:
    # Cloud PostgreSQL (Neon / Supabase) with serverless-safe pre-ping & connection recycling
    _pg_connect_args = {"connect_timeout": 10}
    if "sslmode=" not in _db_url and "localhost" not in _db_url and "127.0.0.1" not in _db_url:
        _pg_connect_args["sslmode"] = "require"

    engine = create_engine(
        _db_url,
        pool_pre_ping=True,
        pool_recycle=240,
        pool_size=int(os.getenv("DB_POOL_SIZE", "10")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "20")),
        pool_timeout=20,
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
            if "firebase_uid" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN firebase_uid VARCHAR(128)")
                conn.exec_driver_sql(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_firebase_uid ON users (firebase_uid) "
                    "WHERE firebase_uid IS NOT NULL"
                )
            if "google_email" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN google_email VARCHAR(120)")
            if "auth_provider" not in cols:
                conn.exec_driver_sql(
                    "ALTER TABLE users ADD COLUMN auth_provider VARCHAR(32) NOT NULL DEFAULT 'password'"
                )
    elif url_str.startswith("postgresql"):
        with engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_number VARCHAR(32)")
            conn.exec_driver_sql(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified INTEGER NOT NULL DEFAULT 0"
            )
            conn.exec_driver_sql(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_verified INTEGER NOT NULL DEFAULT 0"
            )
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS firebase_uid VARCHAR(128)")
            conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_firebase_uid ON users (firebase_uid) "
                "WHERE firebase_uid IS NOT NULL"
            )
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS google_email VARCHAR(120)")
            conn.exec_driver_sql(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS auth_provider VARCHAR(32) NOT NULL DEFAULT 'password'"
            )


def _ensure_assistant_message_columns() -> None:
    """Idempotently add live web `sources_json` column to `assistant_messages` (SQLite & PostgreSQL)."""
    url_str = str(engine.url)
    if url_str.startswith("sqlite"):
        with engine.begin() as conn:
            cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(assistant_messages)").fetchall()}
            if "sources_json" not in cols:
                conn.exec_driver_sql("ALTER TABLE assistant_messages ADD COLUMN sources_json TEXT")
    elif url_str.startswith("postgresql"):
        with engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE assistant_messages ADD COLUMN IF NOT EXISTS sources_json TEXT")


def _ensure_performance_indexes() -> None:
    """Idempotently add composite indexes on hot multi-user queries (SQLite & PostgreSQL)."""
    stmts = [
        "CREATE INDEX IF NOT EXISTS ix_analysis_records_user_date ON analysis_records (user_id, analysis_date)",
        "CREATE INDEX IF NOT EXISTS ix_assistant_conv_user_updated ON assistant_conversations (user_id, updated_at)",
        "CREATE INDEX IF NOT EXISTS ix_assistant_msg_conv_id ON assistant_messages (conversation_id, id)",
        "CREATE INDEX IF NOT EXISTS ix_otp_channel_dest_used ON otp_challenges (channel, destination, used, id)",
        "CREATE INDEX IF NOT EXISTS ix_lesion_spots_user_updated ON lesion_spots (user_id, updated_at)",
        "CREATE INDEX IF NOT EXISTS ix_skin_conditions_group_tier ON skin_conditions (clinical_group, tier)",
    ]
    with engine.begin() as conn:
        for stmt in stmts:
            conn.exec_driver_sql(stmt)


def _prune_expired_otps(db: Session) -> None:
    """Remove expired OTP challenge rows older than 24h so the table stays small under load."""
    try:
        from app.models.tables import OtpChallenge

        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        db.query(OtpChallenge).filter(OtpChallenge.expires_at < cutoff).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()


def init_db() -> None:
    """Create all required tables, indexes, default local user, and seed local model registry."""
    import logging

    from app.models import tables  # noqa: F401
    from app.services.auth_service import ensure_default_local_user
    from app.services.mlops_service import seed_baseline_model_versions

    settings.ensure_directories()
    Base.metadata.create_all(bind=engine)
    _ensure_user_otp_columns()
    _ensure_assistant_message_columns()
    _ensure_performance_indexes()

    db = SessionLocal()
    try:
        ensure_default_local_user(db)
        seed_baseline_model_versions(db)
        try:
            from app.services.disease_catalog_service import seed_skin_conditions_table

            seed_skin_conditions_table(db)
        except Exception as exc:
            db.rollback()
            logging.getLogger(__name__).warning("Skin condition catalog seed skipped: %s", exc)
        _prune_expired_otps(db)
    finally:
        db.close()
