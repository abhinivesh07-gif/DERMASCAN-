# ==============================================================================
# DermaScan AI — Multi-Arch Production Docker Image (ARM64 & AMD64)
# Tuned for Oracle Cloud Always Free (up to 24 GB RAM / 4 OCPUs ARM Ampere)
# and any 2 GB+ Linux VPS / Docker host.
# ==============================================================================

# Stage 1: Build the React 18 + Vite frontend bundle
FROM node:20-slim AS frontend-build
WORKDIR /app/frontend

COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund

COPY frontend/ .
RUN npm run build

# Stage 2: Python 3.11 + PyTorch + FastAPI backend serving the built SPA
FROM python:3.11-slim

RUN useradd -m -u 1000 user
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    HOST=0.0.0.0 \
    LAZY_LOAD_MODELS=true \
    MAX_CACHED_VISION_MODELS=3 \
    TORCH_NUM_THREADS=4 \
    ENABLE_PERSONAL_BOT=false \
    ENABLE_OFFLINE_TRANSLATOR=false \
    HOME=/home/user \
    PATH="/home/user/.local/bin:$PATH"

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    fonts-dejavu-core \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
# Support both Oracle Cloud Ampere ARM64 (aarch64) and x86_64 CPU wheels cleanly
RUN pip install --no-cache-dir --upgrade pip && \
    ARCH="$(uname -m)" && \
    if [ "$ARCH" = "aarch64" ] || [ "$ARCH" = "arm64" ]; then \
      sed -e 's/+cpu//g' -e '/download.pytorch.org/d' backend/requirements.txt > /tmp/req_arm64.txt && \
      pip install --no-cache-dir -r /tmp/req_arm64.txt; \
    else \
      pip install --no-cache-dir -r backend/requirements.txt; \
    fi

COPY --chown=user:user backend/ ./backend/
COPY --chown=user:user run.py ./run.py
COPY --chown=user:user --from=frontend-build /app/frontend/dist ./frontend/dist
COPY --chown=user:user frontend/src/locales ./frontend/src/locales

RUN mkdir -p /app/backend/uploads /app/backend/reports /app/data && \
    chown -R user:user /app

USER user

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=25s --retries=3 \
  CMD curl -fsS http://127.0.0.1:${PORT:-8000}/api/health || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --app-dir /app/backend --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
