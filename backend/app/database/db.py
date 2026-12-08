"""
SQLite Database configuration and automatic initialization via SQLAlchemy.
"""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from typing import Generator

from app.config import settings

# SQLite offline engine with check_same_thread=False for FastAPI concurrency
engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False},
    echo=False,
)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    """Ensure SQLite enforces ON DELETE CASCADE and foreign key integrity."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_user_otp_columns() -> None:
    """Idempotently add OTP verification columns to existing SQLite `users` tables."""
    if not str(engine.url).startswith("sqlite"):
        return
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
