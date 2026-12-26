"""
Application configuration loaded securely from environment variables (.env).

All secrets and optional API keys remain strictly on the backend and are never
exposed to frontend JavaScript. Core AI inference operates 100% offline with
zero external API dependency.
"""

from pathlib import Path
import os
import secrets
from dotenv import load_dotenv

# Project root: DermaScan-AI/
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"

if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH)


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _resolve_path(raw: str, default_rel: str) -> Path:
    p = Path(raw) if raw else Path(default_rel)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    return p


class Settings:
    APP_NAME: str = os.getenv("APP_NAME", "DermaScan AI")
    APP_ENV: str = os.getenv("APP_ENV", "development")
    IS_PRODUCTION: bool = APP_ENV.strip().lower() in {"production", "prod"}
    HOST: str = os.getenv("HOST", "127.0.0.1")
    PORT: int = int(os.getenv("PORT", "8000"))

    # Render 512 MB RAM & Lazy-Loading Controls
    LAZY_LOAD_MODELS: bool = _parse_bool_env("LAZY_LOAD_MODELS", True)
    MAX_CACHED_VISION_MODELS: int = max(
        1, int(os.getenv("MAX_CACHED_VISION_MODELS", "1" if IS_PRODUCTION else "2"))
    )
    ENABLE_PERSONAL_BOT: bool = _parse_bool_env("ENABLE_PERSONAL_BOT", not IS_PRODUCTION)
    ENABLE_OFFLINE_TRANSLATOR: bool = _parse_bool_env("ENABLE_OFFLINE_TRANSLATOR", not IS_PRODUCTION)
    TORCH_NUM_THREADS: int = max(1, int(os.getenv("TORCH_NUM_THREADS", "1" if IS_PRODUCTION else "2")))
    RATE_LIMIT_ENABLED: bool = _parse_bool_env("RATE_LIMIT_ENABLED", True)

    def is_personal_bot_enabled(self) -> bool:
        """Dynamic runtime check so env overrides (e.g. production or tests) apply immediately."""
        if os.getenv("DERMASCAN_DISABLE_LOCAL_LLM", "").strip().lower() in {"1", "true", "yes"}:
            return False
        raw = os.getenv("ENABLE_PERSONAL_BOT")
        if raw is not None and raw.strip() != "":
            return raw.strip().lower() in {"1", "true", "yes", "on"}
        env_now = os.getenv("APP_ENV", self.APP_ENV).strip().lower()
        return env_now not in {"production", "prod"}

    def is_offline_translator_enabled(self) -> bool:
        """Dynamic runtime check so NLLB-200 stays disabled by default in 512 MB production."""
        if os.getenv("DERMASCAN_DISABLE_TRANSLATOR", "").strip().lower() in {"1", "true", "yes"}:
            return False
        raw = os.getenv("ENABLE_OFFLINE_TRANSLATOR")
        if raw is not None and raw.strip() != "":
            return raw.strip().lower() in {"1", "true", "yes", "on"}
        env_now = os.getenv("APP_ENV", self.APP_ENV).strip().lower()
        return env_now not in {"production", "prod"}

    DATABASE_PATH: Path = _resolve_path(os.getenv("DATABASE_PATH", ""), "database/dermascan.db")
    MODEL_DIR: Path = _resolve_path(os.getenv("MODEL_DIR", ""), "backend/saved_model")
    MODEL_REGISTRY_DIR: Path = _resolve_path(os.getenv("MODEL_REGISTRY_DIR", ""), "backend/saved_model/registry")
    UPLOAD_DIR: Path = _resolve_path(os.getenv("UPLOAD_DIR", ""), "backend/uploads")
    REPORTS_DIR: Path = _resolve_path(os.getenv("REPORTS_DIR", ""), "backend/reports")
    RESEARCH_STORAGE_DIR: Path = _resolve_path(os.getenv("RESEARCH_STORAGE_DIR", ""), "backend/research_storage")
    FRONTEND_DIST_DIR: Path = PROJECT_ROOT / "frontend" / "dist"

    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "10"))
    MAX_UPLOAD_BYTES: int = MAX_UPLOAD_MB * 1024 * 1024
    ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
    ALLOWED_MIME_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}

    SECRET_KEY: str = os.getenv("SECRET_KEY") or secrets.token_hex(32)

    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
        ).split(",")
        if o.strip()
    ]

    # Optional cloud integrations (never required; app works 100% offline without)
    DATABASE_URL_OVERRIDE: str = os.getenv("DATABASE_URL", "")
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_ANON_KEY: str = os.getenv("SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_ROLE_KEY: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    SUPABASE_STORAGE_BUCKET: str = os.getenv("SUPABASE_STORAGE_BUCKET", "dermascan-images")
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")
    LLM_API_BASE_URL: str = os.getenv("LLM_API_BASE_URL", "")
    LLM_MODEL_NAME: str = os.getenv("LLM_MODEL_NAME", "gemini-3.5-flash-lite")

    # Live Web Search & Grounding (sanctioned zero-key providers enabled by default)
    ENABLE_WEB_SEARCH: bool = _parse_bool_env("ENABLE_WEB_SEARCH", True)
    DISEASE_LIVE_REFRESH_TTL_HOURS: int = int(os.getenv("DISEASE_LIVE_REFRESH_TTL_HOURS", "24"))
    TAVILY_API_KEY: str = os.getenv("TAVILY_API_KEY", "")
    SERPER_API_KEY: str = os.getenv("SERPER_API_KEY", "")
    GEMINI_NATIVE_SEARCH_GROUNDING: bool = _parse_bool_env("GEMINI_NATIVE_SEARCH_GROUNDING", False)
    HF_TOKEN: str = os.getenv("HF_TOKEN", "")
    EXTERNAL_TELEMEDICINE_API_KEY: str = os.getenv("EXTERNAL_TELEMEDICINE_API_KEY", "")
    OPTIONAL_NOTIFICATION_WEBHOOK_KEY: str = os.getenv("OPTIONAL_NOTIFICATION_WEBHOOK_KEY", "")

    # Optional Firebase Web Auth (Google Sign-In / Account Linking)
    FIREBASE_API_KEY: str = os.getenv("FIREBASE_API_KEY", "")
    FIREBASE_AUTH_DOMAIN: str = os.getenv("FIREBASE_AUTH_DOMAIN", "")
    FIREBASE_PROJECT_ID: str = os.getenv("FIREBASE_PROJECT_ID", "")
    FIREBASE_APP_ID: str = os.getenv("FIREBASE_APP_ID", "")

    # Real Email (SMTP / HTTPS Relay) OTP delivery providers
    SMTP_HOST: str = os.getenv("SMTP_HOST", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM_EMAIL: str = os.getenv("SMTP_FROM_EMAIL", "")
    SMTP_USE_SSL: bool = os.getenv("SMTP_USE_SSL", "false").strip().lower() in {"1", "true", "yes", "on"}
    EMAIL_WEBHOOK_URL: str = os.getenv("EMAIL_WEBHOOK_URL", "")
    EMAIL_WEBHOOK_SECRET: str = os.getenv("EMAIL_WEBHOOK_SECRET", "")
    BREVO_API_KEY: str = os.getenv("BREVO_API_KEY", "")
    RESEND_API_KEY: str = os.getenv("RESEND_API_KEY", "")

    MEDICAL_DISCLAIMER: str = (
        "DermaScan AI provides experimental AI-based image analysis and is not a "
        "substitute for professional medical diagnosis. Predictions may be inaccurate. "
        "Consult a qualified dermatologist for medical evaluation."
    )

    def ensure_directories(self) -> None:
        self.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.MODEL_DIR.mkdir(parents=True, exist_ok=True)
        self.MODEL_REGISTRY_DIR.mkdir(parents=True, exist_ok=True)
        self.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        self.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (self.RESEARCH_STORAGE_DIR / "pending").mkdir(parents=True, exist_ok=True)
        (self.RESEARCH_STORAGE_DIR / "approved").mkdir(parents=True, exist_ok=True)
        (self.RESEARCH_STORAGE_DIR / "datasets").mkdir(parents=True, exist_ok=True)

    @property
    def database_url(self) -> str:
        raw = (self.DATABASE_URL_OVERRIDE or "").strip().strip('"').strip("'")
        if raw:
            # Normalize Neon / Supabase / Render postgres URLs for SQLAlchemy + psycopg3
            if raw.startswith("postgres://"):
                return "postgresql+psycopg://" + raw[len("postgres://") :]
            if raw.startswith("postgresql://") and "+psycopg" not in raw.split("://", 1)[0]:
                return "postgresql+psycopg://" + raw[len("postgresql://") :]
            return raw
        return f"sqlite:///{self.DATABASE_PATH.as_posix()}"

    @property
    def database_backend(self) -> str:
        url = self.database_url.lower()
        if url.startswith("postgresql"):
            return "postgresql"
        return "sqlite"

    @property
    def optional_external_integrations(self) -> dict[str, bool]:
        """Expose only boolean configuration status — never secret key values."""
        return {
            "cloud_postgres_configured": self.database_backend == "postgresql",
            "supabase_configured": bool(self.SUPABASE_URL and self.SUPABASE_ANON_KEY),
            "llm_assistant_api_configured": bool(self.LLM_API_KEY or os.getenv("GEMINI_API_KEY")),
            "huggingface_token_configured": bool(self.HF_TOKEN),
            "telemedicine_api_configured": bool(self.EXTERNAL_TELEMEDICINE_API_KEY),
            "notification_webhook_configured": bool(self.OPTIONAL_NOTIFICATION_WEBHOOK_KEY),
            "email_otp_smtp_configured": bool(
                (self.SMTP_HOST and self.SMTP_USER and self.SMTP_PASSWORD)
                or self.EMAIL_WEBHOOK_URL
                or self.BREVO_API_KEY
                or self.RESEND_API_KEY
            ),
            "firebase_google_auth_configured": bool(
                self.FIREBASE_API_KEY and self.FIREBASE_AUTH_DOMAIN and self.FIREBASE_PROJECT_ID
            ),
            "web_search_enabled": self.ENABLE_WEB_SEARCH,
            "skin_disease_catalog_enabled": True,
            "core_ai_requires_api_key": False,
        }


settings = Settings()
settings.ensure_directories()
