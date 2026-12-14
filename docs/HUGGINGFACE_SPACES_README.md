---
title: DermaScan AI
emoji: 🩺
colorFrom: gray
colorTo: teal
sdk: docker
app_port: 7860
pinned: false
---

# DermaScan AI — 16 GB RAM Cloud Deployment (Hugging Face Spaces)

This Space runs **DermaScan AI** on **16 GB RAM / 2 vCPU / 50 GB Disk** (Free CPU Basic tier) with:
- All **3 PyTorch EfficientNet-B0 models** cached simultaneously (`MAX_CACHED_VISION_MODELS=3`) for fast zero-OOM inference.
- **Neon Cloud PostgreSQL** persistent storage (`DATABASE_URL` secret).
- **Email OTP Verification** via HTTPS relay (`EMAIL_WEBHOOK_URL`) or SMTP (`SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`).
- **Gemini Vision & Clinical Assistant** (`GEMINI_API_KEY` secret).
