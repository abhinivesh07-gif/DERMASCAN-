"""
DermaScan AI — FastAPI Offline Backend Entrypoint.

Serves:
  - REST API under `/api/*`
  - Local uploaded images & Grad-CAM heatmaps under `/uploads/*`
  - Built React production frontend (`frontend/dist`) at `/` for zero-internet
    single-command localhost execution.
"""

from __future__ import annotations

from collections import deque
from contextlib import asynccontextmanager
import os
from pathlib import Path
import sys
import threading
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

# Ensure `backend/` is on sys.path whether run from project root or backend/
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.database.db import SessionLocal, init_db
from app.models.tables import ModelVersion
from app.routes import analysis, assistant, body_map, hybrid, mlops, system, users
from ml.predict import DermaScanPredictor


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_directories()
    init_db()
    # Strict lazy initialization: reads only tiny JSON metadata at startup (0 PyTorch weights loaded)
    predictor = DermaScanPredictor(
        model_dir=settings.MODEL_DIR,
        lazy=settings.LAZY_LOAD_MODELS,
        max_cached_models=settings.MAX_CACHED_VISION_MODELS,
    )
    # Restore active SQLite checkpoint paths lazily (supports promoted & rolled-back models without eager RAM load)
    db = SessionLocal()
    try:
        active_rows = db.query(ModelVersion).filter(ModelVersion.is_active == 1).all()
        for row in active_rows:
            ckpt_p = Path(row.checkpoint_path)
            if ckpt_p.exists():
                predictor.configure_mode_checkpoint(
                    mode=row.mode,
                    checkpoint_path=ckpt_p,
                    metrics_path=Path(row.metrics_path) if row.metrics_path else None,
                    version_tag=row.version_tag,
                )
    finally:
        db.close()
    app.state.predictor = predictor
    yield


app = FastAPI(
    title="DermaScan AI — Online Skin Condition Recognition API",
    description=(
        "Cloud-native computer vision REST API for educational skin screening using a "
        "two-stage PyTorch EfficientNet-B0 pipeline (Stage-1 normal-vs-lesion safety gate, "
        "7-class HAM10000 dermoscopic, and 65-class clinical models) with zero-retention "
        "in-memory photo privacy, Neon PostgreSQL persistence, Port-443 Email OTP, and "
        "optional Gemini AI clinical assistant."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

# ------------------------------------------------------------------------------
# TRL-5 Operational Controls: Sliding-Window Rate Limiter, Security Headers &
# Request-ID Tracing
# ------------------------------------------------------------------------------
_RATE_LIMIT_LOCK = threading.Lock()
_RATE_LIMIT_BUCKETS: dict[tuple[str, str], deque[float]] = {}
_RATE_LIMIT_WINDOW_SECONDS = 60.0
_RATE_LIMIT_RULES: dict[tuple[str, str], int] = {
    ("POST", "/api/analyze/precheck"): 40,
    ("POST", "/api/analyze"): 20,
    ("POST", "/api/auth/otp/send"): 8,
    ("POST", "/api/auth/login"): 20,
    ("POST", "/api/auth/google"): 20,
    ("POST", "/api/auth/google/link"): 15,
    ("POST", "/api/auth/register"): 20,
    ("POST", "/api/auth/forgot-password"): 15,
    ("POST", "/api/assistant/chat"): 40,
    ("POST", "/api/assistant/chat-with-file"): 20,
    ("POST", "/api/assistant/transcribe"): 25,
}


def reset_rate_limits() -> None:
    """Clear sliding-window rate-limit buckets (for isolated automated test runs)."""
    with _RATE_LIMIT_LOCK:
        _RATE_LIMIT_BUCKETS.clear()


def _extract_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return str(request.client.host)
    return "unknown"


def _apply_security_and_tracing_headers(
    response, request: Request, request_id: str, elapsed_ms: float
) -> None:
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.1f}"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
    if (
        request.headers.get("x-forwarded-proto", "").lower() == "https"
        or request.url.scheme == "https"
    ):
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


@app.middleware("http")
async def security_tracing_and_rate_limit_middleware(request: Request, call_next):
    t0 = time.perf_counter()
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]

    enforce_rl = settings.RATE_LIMIT_ENABLED and (
        not os.getenv("PYTEST_CURRENT_TEST")
        or os.getenv("DERMASCAN_ENFORCE_RATE_LIMIT_IN_TESTS") == "1"
    )
    rule_key = (request.method.upper(), request.url.path)
    limit = _RATE_LIMIT_RULES.get(rule_key) if enforce_rl else None
    if limit is not None:
        now = time.monotonic()
        bucket_key = (_extract_client_ip(request), f"{rule_key[0]}:{rule_key[1]}")
        with _RATE_LIMIT_LOCK:
            cutoff = now - _RATE_LIMIT_WINDOW_SECONDS
            if len(_RATE_LIMIT_BUCKETS) > 4000:
                stale_keys = [
                    k for k, dq in _RATE_LIMIT_BUCKETS.items() if not dq or dq[-1] <= cutoff
                ]
                for k in stale_keys:
                    _RATE_LIMIT_BUCKETS.pop(k, None)
                if len(_RATE_LIMIT_BUCKETS) > 6000:
                    overflow = len(_RATE_LIMIT_BUCKETS) - 5000
                    for k in list(_RATE_LIMIT_BUCKETS.keys())[:overflow]:
                        _RATE_LIMIT_BUCKETS.pop(k, None)
            q = _RATE_LIMIT_BUCKETS.setdefault(bucket_key, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(_RATE_LIMIT_WINDOW_SECONDS - (now - q[0])) + 1)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                resp_429 = JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please wait a moment and try again."},
                    headers={"Retry-After": str(retry_after)},
                )
                _apply_security_and_tracing_headers(resp_429, request, request_id, elapsed_ms)
                return resp_429
            q.append(now)

    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _apply_security_and_tracing_headers(response, request, request_id, elapsed_ms)
    return response

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=r"https://.*\.(up\.railway\.app|onrender\.com|hf\.space|vercel\.app|netlify\.app)",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routers
app.include_router(system.router)
app.include_router(analysis.router)
app.include_router(body_map.router)
app.include_router(assistant.router)
app.include_router(hybrid.router)
app.include_router(mlops.router)
app.include_router(users.router)

# Zero-Retention Privacy: /uploads is intentionally NOT mounted so user photos are never publicly served.
settings.ensure_directories()
app.mount(
    "/research-media",
    StaticFiles(directory=str(settings.RESEARCH_STORAGE_DIR)),
    name="research-media",
)

# Digital Asset Links endpoint for Google Play Trusted Web Activity (TWA / .aab)
@app.get("/.well-known/assetlinks.json", include_in_schema=False)
def android_asset_links():
    pkg = (os.getenv("ANDROID_PACKAGE_NAME") or "").strip()
    fps_raw = (os.getenv("ANDROID_SHA256_CERT_FINGERPRINT") or "").strip()
    if not pkg or not fps_raw:
        return JSONResponse(content=[], media_type="application/json")
    fps = [fp.strip() for fp in fps_raw.split(",") if fp.strip()]
    return JSONResponse(
        content=[
            {
                "relation": ["delegate_permission/common.handle_all_urls"],
                "target": {
                    "namespace": "android_app",
                    "package_name": pkg,
                    "sha256_cert_fingerprints": fps,
                },
            }
        ],
        media_type="application/json",
    )


# Serve compiled React frontend if built (enables 100% offline single-command execution)
if settings.FRONTEND_DIST_DIR.exists():
    assets_dir = settings.FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    _NO_CACHE_HEADERS = {
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache",
        "Expires": "0",
    }

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if (
            full_path.startswith("api/")
            or full_path.startswith("uploads/")
            or full_path.startswith("research-media/")
        ):
            raise HTTPException(status_code=404, detail="Endpoint not found.")
        candidate = settings.FRONTEND_DIST_DIR / full_path
        if full_path and candidate.is_file():
            if full_path in {"sw.js", "offline.html"}:
                return FileResponse(str(candidate), headers=_NO_CACHE_HEADERS)
            if full_path == "manifest.webmanifest":
                return FileResponse(
                    str(candidate),
                    media_type="application/manifest+json",
                    headers=_NO_CACHE_HEADERS,
                )
            return FileResponse(str(candidate))
        index_html = settings.FRONTEND_DIST_DIR / "index.html"
        if index_html.exists():
            return FileResponse(str(index_html), headers=_NO_CACHE_HEADERS)
        raise HTTPException(status_code=404, detail="Frontend build not found.")
