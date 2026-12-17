# DermaScan AI — Online 65+ Condition Skin AI, Dark Mode UI & 14-Language Assistant

### 🌐 Live High-RAM Cloud Deployment — Railway (`2 GB+` RAM)
> **Live Railway App URL:** **[https://dermascan-ai-production-acc80431.up.railway.app](https://dermascan-ai-production-acc80431.up.railway.app)**
>
> Deployed from our auto-built public Docker image **`ghcr.io/abhinivesh07-gif/dermascan-ai:latest`** (`.github/workflows/docker_publish.yml`) with **`2 GB+` RAM**, all **3 PyTorch EfficientNet-B0 models** cached simultaneously (`MAX_CACHED_VISION_MODELS=3`), and **Neon Cloud PostgreSQL** (`sslmode=require`).

> **Medical Safety Disclaimer:** *DermaScan AI is an educational and research-grade AI screening tool and is **not** a substitute for professional medical diagnosis or treatment. Predictions may be inaccurate and never represent a confirmed medical diagnosis. Always consult a qualified dermatologist for clinical evaluation.*

**DermaScan AI** is a full-stack **online** dermatology AI platform (Obsidian Dark-Mode Web App with Lenis smooth-scroll & Framer Motion tactile physics, Multi-Arch `24 GB`-Ready Docker FastAPI Backend, Neon Cloud PostgreSQL, and Flutter Android App) supporting **65+ clinical skin conditions**, **7 dermoscopic pigmented-lesion categories (HAM10000)**, **Stage-1 Normal-Skin & Non-Skin screening**, **real-time Photo Quality & Lighting Coach**, **Grad-CAM visual explainability**, **14 languages**, **Login-First Verification Consent → Email OTP authentication**, **ChatGPT-style per-user saved assistant chats**, and **centered-frame live camera capture**.

---

## What's New (Latest Updates)

- **Live Gemini AI Assistant (`gemini-3.5-flash-lite`) + Automatic Self-Learning Memory & Follow-Up Chips (`backend/app/services/assistant_service.py`, `frontend/src/pages/AssistantPage.tsx`):**
  - Connected live Google Gemini (`GEMINI_API_KEY` / `LLM_MODEL_NAME=gemini-3.5-flash-lite`) for natural, interactive answers to both dermatology and everyday questions, with clickable Gemini-style contextual follow-up chips.
  - Added automatic self-learning memory (`_auto_learn_from_message`) that persists user preferences, allergies, and taught facts into Neon PostgreSQL (`BotKnowledgeItem`) across sessions.
- **Instant Calm Non-Skin Verification (`frontend/src/utils/imageQualityCoach.js`, `frontend/src/pages/AnalyzePage.jsx`, `backend/ml/predict.py`):**
  - Pre-scan browser verification and Gate-0 backend screening immediately catch wallpapers, landscapes, and non-skin images with a calm, zero-stress guidance card instead of alarming error banners.
- **Authentic Account Flow — Register → Verification Consent → Email OTP → Re-Login (`frontend/src/pages/AuthPage.tsx`, `frontend/src/App.jsx`):**
  - Replaced the cluttered 4-tab view with a clean single-focus flow: first-time users see **Create Account**, then **Account Verification Choice → 6-Digit Email OTP Confirmation** (delivered via Port-443 HTTPS relay), and after logging out, a clean **Username & Password Sign-In** screen.
- **Zero-Retention Photo Privacy, Strict Account-Owner Isolation & Raw Data Purge (`backend/app/services/analysis_service.py`, `backend/app/routes/analysis.py`, `backend/app/main.py`, `.gitignore`):**
  - Uploaded skin photos are processed strictly in memory and **never saved to disk or persisted to any user account** (`image_path = ""`, public `/uploads` mount removed).
  - All `/api/history*` and `/api/analyses*` endpoints enforce strict per-account ownership (`user_id == owner_uid`), ensuring private scan summaries, probabilities, and reports are visible **only to the signed-in account holder**.
  - Audited and purged all irrelevant raw training data (`data/`), legacy uploaded test images (`backend/uploads/`), and unused offline `1.48 GB` LoRA bot artifacts (`backend/saved_model/personal_bot/`, including `10.89 MB` tracked `tokenizer.json`) so the repository stays lean and contains zero raw user/training data.
- **3-View Weighted TTA & Confidence Calibration Restoration (`backend/ml/predict.py`):**
  - Upgraded Stage-2 inference to a 3-view weighted ensemble (`60%` primary + `25%` horizontal flip + `15%` centered 85% lesion crop), relaxed over-aggressive Stage-2 OOD/uncertainty cutoffs on smartphone captures, and sharpened inference temperature calibration to prevent rapid confidence drops while preserving Top-1/Top-3/Top-5 accuracy.
- **Migrated from Render (`512 MB`) to Oracle Cloud Always Free (Up to `24 GB RAM`, Full Docker & SMTP) (`Dockerfile`, `docker-compose.yml`, `deploy/oracle_cloud_setup.sh`):**
  - Replaced legacy `render.yaml` (`512 MB` RAM limit & blocked SMTP) with a multi-arch (`ARM64` Ampere + `AMD64`) `Dockerfile`, `docker-compose.yml` with persistent volumes (`uploads`, `reports`, `data`), and a 1-command Ubuntu deployment script (`deploy/oracle_cloud_setup.sh`).
  - Configured `MAX_CACHED_VISION_MODELS=3`, `TORCH_NUM_THREADS=4`, and `2` Uvicorn workers for fast, zero-OOM inference and native Gmail SMTP (`587`/`465`) Email OTP delivery.

---

## TRL-5 Readiness & Validation Evidence

> **Declared Readiness Level:** **TRL 5 Complete** — Non-diagnostic educational dermatological screening prototype validated in a relevant integrated cloud environment (**Railway + Neon Cloud PostgreSQL + Port-443 Email OTP + Gemini AI**). Clinical deployment (TRL 6–9) remains subject to prospective IEC/IRB human-subject trials and regulatory clearance.

- **Validation Report & Traceability Matrix:** [`docs/TRL5_VALIDATION_REPORT.md`](docs/TRL5_VALIDATION_REPORT.md)
- **ISO 14971-Style Risk & FMEA Register:** [`docs/TRL5_RISK_FMEA.md`](docs/TRL5_RISK_FMEA.md)
- **Machine-Readable Validation Artifact (`19/19` Gates PASS):** [`docs/trl5_validation_report.json`](docs/trl5_validation_report.json) (reproducible via `python scripts/trl5_validation_suite.py`)
- **Deep Operational Readiness Probe:** `GET /api/ready` (verifies live DB connectivity, all 3 FP16 checkpoints, compiled SPA bundle, zero-retention disk cleanliness, security headers, and rate-limiter status)
- **Automated CI Quality Gate:** [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (runs `test_trl5_readiness.py`, `test_otp_auth.py`, `test_hybrid_and_otp_relay.py`, `test_account_settings_privacy.py`, `test_api.py`, plus Vite production build on every push to `main`)
- **Login-First Gate & Verification Consent → OTP Confirmation Flow (`frontend/src/App.jsx`, `frontend/src/pages/AuthPage.tsx`):**
  - Unauthenticated visitors are now routed directly to `/auth` so users sign in first before accessing the scanner, dashboard, or clinical tools.
  - Immediately after signing in or registering, the app displays the user's live verification status (**Verified** / **Not Verified**) and asks whether they agree to verify via Email OTP. Agreeing sends a 6-digit code and opens the OTP confirmation screen; declining lets them proceed as unverified with the option to verify anytime.
- **Fixed SMTP TLS Verification & Free Cloud HTTPS Email Relay (`backend/app/services/otp_service.py`, `docs/google_apps_script_email_relay.gs`):**
  - Fixed SMTP TLS hostname/SNI verification (`ssl.create_default_context()`) and automatic `587` STARTTLS ↔ `465` SSL fallback, plus Gmail App Password whitespace normalization.
  - Added a ready-to-deploy Google Apps Script HTTPS Port 443 email relay (`docs/google_apps_script_email_relay.gs`) for free cloud hosts (like Render Free Tier) that block outbound SMTP ports `465`/`587`.
- **Refined Obsidian Clinical Dark Theme (`frontend/src/index.css`):**
  - Replaced glowing neon-blue gradients and radial blobs with a restrained, editorial matte-obsidian dark workstation aesthetic (`#09090B` canvas, `#111215` matte cards, crisp `1px` neutral hairline borders, zinc typography, and disciplined clinical teal accents).
- **HTTPS Port 443 Email OTP Relay + IPv4 SMTP (`backend/app/services/otp_service.py`):** Added multi-transport Email OTP delivery supporting **HTTPS Port 443** relays (`EMAIL_WEBHOOK_URL` e.g. Google Apps Script Gmail relay, `BREVO_API_KEY`, `RESEND_API_KEY`) for free cloud hosts that block outbound SMTP ports (`465`/`587`), while preserving IPv4-first SMTP (`587` STARTTLS -> `465` SSL) for local runs.
- **Image-Specific Dynamic Analysis & Hybrid Multimodal Vision (`backend/ml/vision_hybrid.py`, `backend/ml/predict.py`, `backend/app/services/analysis_service.py`, `frontend/src/pages/ResultsPage.jsx`):**
  - Added 2-view horizontal-flip Test-Time Augmentation (TTA), tightened clinical uncertainty thresholds so weak `~30%` split predictions aren't mislabeled as diseases, and added per-image spatial **Grad-CAM focus coordinates** into `general_observations`.
  - Fixed `ResultsPage.jsx` so **Observations**, **Recommendations**, and **Normal Skin** cards display dynamic per-image findings from the backend instead of hardcoded static texts, and improved mobile camera viewfinder framing in `CameraCapture.jsx`.
  - Added zero-storage optional **Gemini Vision** second-opinion verification (`LLM_API_KEY` / `GEMINI_API_KEY`) for accurate photo-specific observations, normal vs. lesion validation, and personalized next steps across desktop & mobile (0 MB extra container storage).
  - Upgraded `assistant_service.py` with automatic Gemini model fallback, user-scoped scan context injection, and expanded symptom aliases.
- **Live Public Cloud Deployment + Free Neon Cloud PostgreSQL (`https://dermascan-ai-b5kx.onrender.com`):** Upgraded the database engine (`backend/app/database/db.py`, `backend/app/config.py`, `backend/requirements.txt`) with `psycopg[binary]`, automatic `postgres://` / `postgresql://` URL normalization, SSL & serverless connection pooling (`pool_pre_ping`, `pool_recycle=300`), and PostgreSQL-safe migrations — deployed live on Render Free Tier with persistent Neon PostgreSQL storage and Gmail Email OTP enabled.
- **Mobile-First `360px` Smartphone Optimization:** Audited and polished every page on narrow mobile screens (`360×800`) — responsive header spacing so the menu button never clips, stacked mobile validation metric cards on `/about`, clipped-free Recharts date & category margins on `/dashboard`, full-wrapping chat headers on `/assistant`, high-contrast frosted thumbnail badges on `/history`, and a native-style Mobile Touch Bottom Dock.
- **Account Settings & Privacy Controls (inside `/auth`):** Signed-in users can now edit their display name & email (`PATCH /api/auth/profile` with automatic token rotation), change or set their password (`POST /api/auth/change-password`, supporting both password accounts and verified Email-OTP accounts), download a complete portable JSON archive of their profile, skin scan history & saved AI assistant chats (`GET /api/auth/export`), or permanently erase their account, uploaded images, Grad-CAM heatmaps, and chat history with `DELETE` confirmation (`DELETE /api/auth/account`), covered by automated tests in `tests/test_account_settings_privacy.py`.
- **Photo Quality & Lighting Coach (Pre-Scan Computer Vision Check):** Added a zero-latency client-side pre-scan quality engine (`frontend/src/utils/imageQualityCoach.js`, `frontend/src/components/PhotoQualityCoach.jsx`, integrated into `AnalyzePage.jsx` & `CameraCapture.jsx`) with Fitzpatrick I–VI skin-tone-fair lighting thresholds:
  - Evaluates **Focus & Sharpness** (central 3×3 Laplacian variance + gradient energy), **Lighting & Glare** (luminance, flash glare clip, shadow clip, quadrant uniformity), **Framing & Distance** (central skin-tone coverage & aspect ratio), and **Resolution**.
  - Renders an animated `0–100` score ring, 4 live metric tiles, tailored retaking tips, and 1-tap **Retake with Live Coach** / **Upload Clearer Photo** actions.
  - Live Camera HUD samples the centered reticle every `450 ms`, dynamically tinting the capture box (**Emerald = Ready**, **Amber = Adjust**, **Red = Too Dark / Blurry**) and scoring captured snapshots before confirming.
- **Cinematic Biometric Page-Opening Visuals:** Every route switch (**Home**, **Knowledge**, **Analyze**, **Dashboard**, **AI Assistant**, **History**, **Account**, **About**, **Results**) plays a realistic ~1.2 s frosted obsidian/ice glass opening curtain (`frontend/src/components/PageOpeningCurtain.jsx`, `frontend/src/App.jsx`) featuring glowing scanner reticle brackets, expanding pulse & telemetry rings, a sweeping horizontal cyan scan beam, per-route icon/title/subtitle, and a smooth luminous progress bar before gently revealing the destination page.
- **Authentic Scrolling & Tactile Touch Physics Engine:** Powered by **Lenis** + **Framer Motion** (`frontend/src/components/AuthenticMotionProvider.jsx`, `frontend/src/components/Layout.jsx`, `frontend/src/components/LanguageSelector.jsx`, `frontend/src/index.css`):
  - Inertial exponential smooth scrolling (`syncTouch`, smooth wheel damping, automatic nested-scroll handoff for chat threads & dropdowns), GPU-composited top scroll-progress hairline, dynamic scrolled header elevation, and a spring-animated floating **Back-to-Top** button.
  - Zero-delay tap feel (`touch-action: manipulation`), instant spring press-release compression (`data-pressed`), pointer-origin cyan touch ripples, 8 ms mobile micro-haptics (`navigator.vibrate`), desktop specular glass card sheen, spring-animated drawers/dropdowns, and a frosted-glass **Mobile Quick-Navigation Bottom Dock**.
- **Professional Obsidian-and-Cyan App Icon & Cross-Platform Branding:** Designed a unified clinical scanner reticle + frosted glass lens + medical cross icon across browser multi-size favicons (`frontend/public/favicon.ico`), PWA icons & manifest (`icon-192.png`, `icon-512.png`, `app-icon.png`, `manifest.webmanifest`), header/hero branding (`frontend/src/assets/logo.png`), and all 5 Flutter/Android `mipmap-*` & adaptive `drawable-*` launcher icon densities.
- **Luxury Dark Mode (Default) + Light Mode Toggle:** Redesigned the entire React + Tailwind UI in a midnight-obsidian glass Dark Mode with luminous cyan accents, crisp high-contrast cards/alerts, Recharts dark styling, and a 1-click **Sun/Moon theme toggle** in the header (`frontend/src/index.css`, `frontend/src/components/Layout.jsx`, `frontend/tailwind.config.js`).
- **Online-First Platform Experience:** Removed legacy offline-only wording and offline service-worker caching across all pages and all 14 locales (`frontend/index.html`, `frontend/src/main.jsx`, `frontend/public/sw.js`, `frontend/src/locales/*.json`), keeping the web app lightweight and always fresh.
- **Real Email OTP Authentication & Verification (SMTP):** Added passwordless 6-digit **Email OTP** sign-in and account email verification (`backend/app/services/otp_service.py`, `backend/app/routes/users.py`, `frontend/src/pages/AuthPage.tsx`) using HMAC-SHA256 hashed OTPs, 5-minute TTL, 20-second resend cooldown, 5-attempt lockout, single-use protection, and `.env` hot-reload (works with Gmail App Password, Brevo, Outlook, etc.).
- **ChatGPT-Style Per-User Saved Assistant Chats:** Every prompt and AI reply is persisted per user account in SQLite (`assistant_conversations` & `assistant_messages` tables) with a **Saved Chats** sidebar featuring **+ New Chat**, resume conversation, inline rename, delete, and strict cross-user isolation (`backend/app/models/tables.py`, `backend/app/routes/assistant.py`, `frontend/src/pages/AssistantPage.tsx`).
- **Strictly Skin-Related Suggested Education Topics:** Updated all 6 assistant suggested education prompts across all 14 languages so every topic is focused strictly on skin health and dermatology (`backend/app/services/assistant_service.py`, `backend/ml/condition_translations.py`, `backend/assets/condition_translations_14lang.json.gz`).
- **Normal Skin Detection & Non-Skin Image Guard:**
  - Added **Gate 0 Non-Skin Detection** (`backend/ml/predict.py`, `frontend/src/pages/AnalyzePage.jsx`, `frontend/src/pages/ResultsPage.jsx`) so posters, graphics, screenshots, and unrelated objects are immediately rejected as **Not a Skin Image** (no misleading darkness warnings, no Grad-CAM heatmap over non-skin images, and never saved into scan history).
  - Added **skin-surface & center-region uniformity analysis** (`backend/ml/preprocess.py`) covering Fitzpatrick I–VI tones so clear photos of normal healthy skin (face, hand, arm, cheek — even with room background) accurately return **`NORMAL` (`normal_skin`)** ("Normal skin — no visible skin infection or disease detected") instead of false lesion or low-contrast rejections.
- **Centered-Frame Live Camera + Rear/Front Camera Switcher:**
  - Web (`frontend/src/components/CameraCapture.jsx`): Captures **only** the centered framing box (excluding room background), adds explicit **Rear Camera** & **Front Camera** buttons, requests up to `1920×1080`, and enables continuous autofocus when supported.
  - Mobile Flutter (`mobile/lib/features/analyze/analyze_screen.dart`, `mobile/android/app/src/main/AndroidManifest.xml`): Added explicit **Rear Cam**, **Front Cam**, and **Gallery** buttons plus automatic centered skin-area cropping (`dart:ui`).
- **Render 512 MB RAM Backend Optimization:**
  - Switched `backend/requirements.txt` to official CPU-only PyTorch wheels (`torch==2.7.1+cpu`, `torchvision==0.22.1+cpu`, verified for Python 3.11/3.12/3.13 Linux & Windows) and separated optional local LLM / training packages into `backend/requirements-optional.txt`.
  - Implemented strict lazy model loading & LRU eviction (`LAZY_LOAD_MODELS=true`, `MAX_CACHED_VISION_MODELS=1`), deferred all heavy ML imports (`torch`, `torchvision`, `cv2`, `numpy`, `fpdf`, `httpx`) out of FastAPI startup (`~78 MB` boot RSS, `0` models in memory at boot), and gated optional heavy models (`ENABLE_PERSONAL_BOT=false`, `ENABLE_OFFLINE_TRANSLATOR=false` in production) in `backend/app/config.py`, `backend/ml/predict.py`, `backend/ml/gradcam.py`, and `render.yaml`.

---

## Working Model & App Showcase

| Home & Status | AI Skin Scan Results + Grad-CAM Heatmap |
| :---: | :---: |
| ![DermaScan AI Home](docs/demo/demo_home.png) | ![DermaScan AI Results with Grad-CAM](docs/demo/demo_results.png) |

| 14-Language Plain-Language Disease & Symptom Guide (Tamil Demo) | Personal AI Assistant (14 Languages + Saved Chats) |
| :---: | :---: |
| ![14-Language Knowledge Centre](docs/demo/demo_knowledge_ta.png) | ![Personal AI Assistant](docs/demo/demo_assistant.png) |

| Analytics Dashboard & Trends |
| :---: |
| ![DermaScan AI Dashboard](docs/demo/demo_dashboard.png) |

### Trained Model Confusion Matrices (Held-Out Independent Test Sets)

| 65-Condition Clinical Model (`2,833` Unseen Test Images) | 7-Class HAM10000 Dermoscopic Model (`1,431` Unseen Test Images) |
| :---: | :---: |
| ![65-Condition Confusion Matrix](backend/saved_model/clinical_confusion_matrix.png) | ![HAM10000 Confusion Matrix](backend/saved_model/confusion_matrix.png) |

---

## Quick Start & Deployment

### Option 1 — Run Locally (Web App + API)
```bash
git clone https://github.com/abhinivesh07-gif/DERMASCAN-.git
cd DERMASCAN-
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt

# Copy .env.example to .env and configure Gmail/SMTP for Email OTP (optional)
cp .env.example .env

# Launch the server (pre-built frontend/dist is included!)
python run.py
```
Open **`http://127.0.0.1:8000`** in your browser.

> **Optional Local Heavy AI Packages:** If you want to run the optional `1.47 GB` local Qwen2.5 Personal Bot or training scripts on a machine with ≥ 4 GB RAM/GPU, install `pip install -r backend/requirements-optional.txt` and run `python backend/ml/download_personal_bot.py`.

### Option 2 — Deploy Free (`2 GB–4 GB RAM`, **No Credit Card**) on ClawCloud Run
1. Sign in with your **GitHub account** at **[https://run.claw.cloud](https://run.claw.cloud)** (no credit card required — includes `$5/month` recurring free credits).
2. Click **App Launchpad** → **Create App** and configure:
   - **App Name:** `dermascan-ai`
   - **Image Name:** `ghcr.io/abhinivesh07-gif/dermascan-ai:latest` *(auto-built by GitHub Actions — make sure the package visibility is **Public** under your GitHub Packages)*
   - **CPU / Memory:** `1 vCPU` / **`2 GB RAM`** (or `4 GB RAM`)
   - **Network → Container Port:** `8000` (toggle **Public Access** ON for automatic HTTPS!)
   - **Environment Variables:** Add `DATABASE_URL` (Neon), `SECRET_KEY`, `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_SSL=false`, and optional `GEMINI_API_KEY`.
3. Click **Deploy Application** — ClawCloud automatically issues a live `https://...` URL with `2 GB+` RAM!

### Option 2B — Deploy to Oracle Cloud Always Free (`24 GB RAM`, Card Verification Only)
1. Create a free account at [https://www.oracle.com/cloud/free/](https://www.oracle.com/cloud/free/) and launch an **Ubuntu 22.04 / 24.04** Compute Instance using shape **`VM.Standard.A1.Flex`** (Always Free: up to **4 OCPUs** & **24 GB RAM**, or choose `2 OCPUs` & `12 GB RAM`).
2. In your Oracle Cloud VCN **Subnet → Security List → Ingress Rules**, allow TCP ports **`80`** and **`443`** from `0.0.0.0/0`.
3. SSH into your Oracle Ubuntu VM and run the 1-command installer:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/abhinivesh07-gif/DERMASCAN-/main/deploy/oracle_cloud_setup.sh | bash
   ```
4. Add your Neon `DATABASE_URL`, `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` (Gmail App Password), and optional `GEMINI_API_KEY` into `~/DERMASCAN-/.env`, then restart:
   ```bash
   nano ~/DERMASCAN-/.env
   cd ~/DERMASCAN- && sudo docker compose restart
   ```
5. Open **`http://<YOUR_ORACLE_PUBLIC_IP>`** — your app runs 24/7 with up to `24 GB RAM`, zero sleep, and native Gmail SMTP Email OTP!

### Option 3 — Android App (Direct APK Install • `20.16 MB`)
1. Open the **[Releases](../../releases/latest)** page and download **`DermaScan-AI-Android.apk`** (`arm64-v8a`).
2. Install on your Android phone (allow *Install unknown apps* if prompted).
3. Launch **DermaScan AI** — supports 65+ clinical & 7 dermoscopic conditions, Rear/Front camera with centered skin crop, Grad-CAM heatmap, and 14-language guidance.

### Option 4 — Windows 1-Click Installer
```powershell
irm https://raw.githubusercontent.com/abhinivesh07-gif/DERMASCAN-/main/install.ps1 | iex
```
Or clone and double-click **`Install_DermaScan_AI.bat`** / **`Launch_DermaScan_AI.bat`**.

---

## Key Features & API Highlights

- **3-Model PyTorch Vision Pipeline (`24.2 MB` fp16, Lazy-Loaded with LRU Caching):**
  1. **Stage-1 Normal-vs-Lesion & OOD Gate (`efficientnet_b0_normal_vs_lesion.pt`):** Combined with Gate 0 non-skin rejection and skin-surface uniformity checks to separate healthy normal skin, possible lesions, low-quality images, and non-skin photos/posters.
  2. **65-Condition Clinical Model (`efficientnet_b0_clinical.pt`):** Covers Acne, Eczema, Psoriasis, Rosacea, Melanoma, Basal Cell Carcinoma, Squamous Cell Carcinoma, Vitiligo, Ringworm, Scabies, Warts, Impetigo, Cellulitis, Hives, Dermatitis variants, Melasma, Shingles, Fungal infections, and 47 more dermatological conditions.
  3. **7-Class HAM10000 Dermoscopic Model (`efficientnet_b0_ham10000.pt`):** Pigmented-lesion classification (`nv`, `mel`, `bkl`, `bcc`, `akiec`, `vasc`, `df`).
- **Real Email OTP Endpoints (`/api/auth/otp/*`):**
  - `GET /api/auth/otp/config` — SMTP provider readiness, TTL, cooldown, max attempts
  - `POST /api/auth/otp/send` — Sends a real 6-digit OTP email via SMTP (never exposed in HTTP response)
  - `POST /api/auth/otp/verify` — Verifies OTP, creates/signs in the verified account, and issues a signed session token
- **ChatGPT-Style Assistant Conversations (`/api/assistant/conversations/*`):**
  - `GET /api/assistant/conversations` — Lists all saved chats for the signed-in account
  - `POST /api/assistant/chat` — Auto-creates or appends both user prompt and AI reply to a persisted thread
  - `GET / PATCH / DELETE /api/assistant/conversations/{id}` — Load full history, rename, or delete (strictly per-user)
- **14 Languages + Multilingual Unicode PDF Reports:**
  - Full UI, plain-language disease names, symptoms, causes, next steps, urgent warning signs, skin-only assistant prompts, and downloadable PDFs in **English (`en`), Tamil (`ta`), Hindi (`hi`), Telugu (`te`), Malayalam (`ml`), Kannada (`kn`), Bengali (`bn`), Marathi (`mr`), Gujarati (`gu`), Punjabi (`pa`), Odia (`or`), Assamese (`as`), Urdu (`ur`), and Kashmiri (`ks`)**.

---

## Independent Held-Out Evaluation Metrics

### 1. 65-Condition Clinical Model (`efficientnet_b0_clinical_50plus_v2.0`)
Trained on **`19,825`** verified unique images across **`14,753`** disjoint patient/lesion groups (Fitzpatrick17k + CleanPatrick, SCIN, PAD-UFES-20, DermNet targeted subset), temperature-calibrated ($T = 1.0602$), and evaluated on **`2,833`** unseen held-out test images:

| Metric | Held-Out Test Score |
|---|---:|
| **Top-1 Accuracy (65 classes)** | **53.44%** |
| **Top-3 Accuracy** | **74.55%** |
| **Top-5 Accuracy** | **82.10%** |
| **Fitzpatrick I–II (Light) Top-1** | **51.41%** |
| **Fitzpatrick III–IV (Medium) Top-1** | **54.17%** |
| **Fitzpatrick V–VI (Dark) Top-1** | **51.67%** |

### 2. 7-Class Dermoscopic Model (HAM10000 — `1,431` Unseen Test Images / `1,067` Disjoint Lesions)

| Metric | Held-Out Test Score |
|---|---:|
| **Accuracy** | **82.04%** |
| **Weighted F1-Score** | **81.93%** |
| **Macro F1-Score** | **66.05%** |
| **Expected Calibration Error (ECE)** | **0.0392** ($T = 0.9632$) |

---

## Repository & Architecture Overview

```text
DERMASCAN/
├── backend/
│   ├── requirements.txt             # Lean CPU-only PyTorch production deps (Render 512 MB ready)
│   ├── requirements-optional.txt    # Optional local LLM / NLLB-200 / training & test deps
│   ├── app/
│   │   ├── config.py                # Env-driven flags (LAZY_LOAD_MODELS, SMTP OTP, production defaults)
│   │   ├── main.py                  # FastAPI entrypoint + lazy predictor init + GZipMiddleware + SPA host
│   │   ├── database/db.py           # SQLAlchemy SQLite engine + automatic OTP column migration
│   │   ├── models/tables.py         # Users, Analyses, Predictions, AssistantConversations/Messages, OtpChallenges
│   │   ├── routes/                  # analysis.py, assistant.py (saved chats), users.py (Email OTP), system.py, hybrid.py, mlops.py
│   │   └── services/                # analysis_service.py, assistant_service.py, otp_service.py, report_service.py, hybrid_service.py, mlops_service.py
│   ├── ml/
│   │   ├── predict.py               # Lazy-loaded 3-model PyTorch engine + LRU cache + Gate 0 non-skin + normal-skin verification
│   │   ├── gradcam.py               # Deferred-import Grad-CAM visual explanation generator
│   │   ├── preprocess.py            # Deferred OpenCV quality check + Fitzpatrick I-VI skin-surface uniformity analyzer
│   │   ├── personal_bot.py          # Env-gated optional INT8 Qwen2.5-1.5B + LoRA engine
│   │   ├── offline_translator.py    # Env-gated optional NLLB-200 translator bridge
│   │   └── condition_translations.py # Loader for 589 KB 14-language condition & skin-only prompts pack
│   ├── assets/
│   │   ├── condition_translations_14lang.json.gz  # 589 KB 14-language pack
│   │   └── fonts/                   # Indic/Unicode PDF fonts (NirmalaUI)
│   └── saved_model/                 # Trained fp16 EfficientNet-B0 models (24.2 MB) + metrics
├── frontend/                        # React 18 + Vite + Tailwind Dark Mode + Lenis + Framer Motion + 14-language i18n
│   ├── index.html                   # Instant dark-mode boot script, cache-busted favicons & online metadata
│   ├── public/                      # favicon.ico, icon-192.png, icon-512.png, app-icon.png, manifest.webmanifest, sw.js
│   ├── src/
│   │   ├── index.css                # Midnight-obsidian Dark Mode, tactile touch ripples/press physics & opening curtain styles
│   │   ├── assets/logo.png          # Professional obsidian-and-cyan DermaScan AI brand emblem
│   │   ├── utils/                   # imageQualityCoach.js (client-side CV sharpness, lighting/glare & framing coach)
│   │   ├── components/              # AuthenticMotionProvider, PageOpeningCurtain, PhotoQualityCoach, Layout (Mobile Dock + Theme), CameraCapture (Live HUD + center crop), LanguageSelector
│   │   ├── pages/                   # Home, Dashboard, Analyze, Results, Knowledge, Assistant (Saved Chats), History, Auth (Email OTP), About, MLOps
│   │   └── locales/                 # 14 clean online language JSON bundles
│   └── dist/                        # Pre-built production bundle
├── mobile/                          # Flutter Android app (Rear/Front camera, centered skin crop & adaptive pro launcher icons)
├── tests/                           # Automated verification suites (Render 512 MB, Email OTP, normal skin, saved chats, API, ML)
├── render.yaml                      # Render 512 MB deployment blueprint
├── .env.example                     # Environment configuration template (SMTP Email OTP + memory flags)
└── run.py                           # Single-command cross-platform server launcher
```

---

## Automated Test Suites

Run the core backend, Render 512 MB optimization, Email OTP, normal-skin/non-skin, and ChatGPT-style saved-chat tests:
```bash
pytest tests/test_render_512mb_optimization.py tests/test_otp_auth.py tests/test_normal_skin_and_saved_chats.py tests/test_normal_vs_lesion_outcomes.py tests/test_api.py tests/test_ml_pipeline.py -v
```

---

## Dataset Citations & License
- **HAM10000:** Tschandl, P., Rosendahl, C., & Kittler, H. (2018). *Scientific Data*, 5, 180161. DOI: `10.7910/DVN/DBW86T` (CC BY-NC 4.0).
- **Fitzpatrick17k:** Groh, M. et al. (2021). *Evaluating Deep Neural Networks Trained on Clinical Images in Dermatology with the Fitzpatrick 17k Dataset.* CVPR Workshop.
- **PAD-UFES-20:** Pacheco, A. G. C. et al. (2020). *Data in Brief*, 32, 106221.
- **SCIN:** Ward, A. et al. (2024). *Google Research Skin Condition Image Network.*
