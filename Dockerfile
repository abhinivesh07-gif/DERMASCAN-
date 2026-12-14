# ==============================================================================
# DermaScan AI — High-RAM Cloud Docker Image (16 GB RAM / 2 vCPU / 50 GB Disk)
# Optimized for Hugging Face Spaces (Docker SDK, Port 7860) and any 2 GB+ host
# (Railway, Koyeb, Fly.io, DigitalOcean, VPS).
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

# Create non-root user (UID 1000 required by Hugging Face Spaces)
RUN useradd -m -u 1000 user
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    HOST=0.0.0.0 \
    LAZY_LOAD_MODELS=true \
    MAX_CACHED_VISION_MODELS=3 \
    TORCH_NUM_THREADS=2 \
    ENABLE_PERSONAL_BOT=false \
    ENABLE_OFFLINE_TRANSLATOR=false \
    HOME=/home/user \
    PATH="/home/user/.local/bin:$PATH"

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r backend/requirements.txt

COPY --chown=user:user backend/ ./backend/
COPY --chown=user:user run.py ./run.py
COPY --chown=user:user --from=frontend-build /app/frontend/dist ./frontend/dist

RUN mkdir -p /app/backend/uploads /app/backend/reports /app/data && \
    chown -R user:user /app

USER user

EXPOSE 7860

CMD ["sh", "-c", "uvicorn app.main:app --app-dir /app/backend --host 0.0.0.0 --port ${PORT:-7860} --workers 1"]
