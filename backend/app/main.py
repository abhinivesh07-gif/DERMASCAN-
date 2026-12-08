"""
DermaScan AI — FastAPI Offline Backend Entrypoint.

Serves:
  - REST API under `/api/*`
  - Local uploaded images & Grad-CAM heatmaps under `/uploads/*`
  - Built React production frontend (`frontend/dist`) at `/` for zero-internet
    single-command localhost execution.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import sys

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# Ensure `backend/` is on sys.path whether run from project root or backend/
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.database.db import SessionLocal, init_db
from app.models.tables import ModelVersion
from app.routes import analysis, assistant, hybrid, mlops, system, users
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
    title="DermaScan AI — Offline Skin Condition Recognition API",
    description=(
        "Offline-first computer vision REST API for dermoscopic pigmented skin-lesion "
        "analysis using a locally trained PyTorch EfficientNet-B0 model on HAM10000 "
        "with Grad-CAM visual explainability, SQLite storage, and local PDF reports."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=r"https://.*\.(onrender\.com|hf\.space|vercel\.app|netlify\.app)",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routers
app.include_router(system.router)
app.include_router(analysis.router)
app.include_router(assistant.router)
app.include_router(hybrid.router)
app.include_router(mlops.router)
app.include_router(users.router)

# Serve local uploaded images, Grad-CAM maps, and isolated anonymized research storage
settings.ensure_directories()
app.mount("/uploads", StaticFiles(directory=str(settings.UPLOAD_DIR)), name="uploads")
app.mount(
    "/research-media",
    StaticFiles(directory=str(settings.RESEARCH_STORAGE_DIR)),
    name="research-media",
)

# Serve compiled React frontend if built (enables 100% offline single-command execution)
if settings.FRONTEND_DIST_DIR.exists():
    assets_dir = settings.FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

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
            return FileResponse(str(candidate))
        index_html = settings.FRONTEND_DIST_DIR / "index.html"
        if index_html.exists():
            return FileResponse(str(index_html))
        raise HTTPException(status_code=404, detail="Frontend build not found.")
