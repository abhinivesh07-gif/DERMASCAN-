# DermaScan AI — Online 65+ Condition Skin AI, Zero-Retention Body Map & 14-Language Voice Assistant

### 🌐 Live High-RAM Cloud Deployment — Railway (`2 GB+` RAM)
> **Live App URL:** **[https://dermascan-ai-production-acc80431.up.railway.app](https://dermascan-ai-production-acc80431.up.railway.app)**
> **Public Privacy Policy (Play Store):** **[https://dermascan-ai-production-acc80431.up.railway.app/privacy](https://dermascan-ai-production-acc80431.up.railway.app/privacy)**
> **TRL-5 Readiness Probe:** **[https://dermascan-ai-production-acc80431.up.railway.app/api/ready](https://dermascan-ai-production-acc80431.up.railway.app/api/ready)**
>
> Deployed from our auto-built public Docker image **`ghcr.io/abhinivesh07-gif/dermascan-ai:latest`** (`.github/workflows/docker_publish.yml`, `--workers 1`) with **`2 GB+` RAM**, all **3 PyTorch FP16 EfficientNet-B0 models** cached simultaneously (`MAX_CACHED_VISION_MODELS=3`), **Neon Cloud PostgreSQL** (`sslmode=require`), **Port-443 HTTPS Email OTP relay**, and **Gemini 3.x** multimodal/assistant support.

> **Medical Safety Disclaimer:** *DermaScan AI is an educational, non-diagnostic AI skin screening and dermatologist visit-preparation tool and is **not** a substitute for professional medical diagnosis or treatment. Predictions may be inaccurate and never represent a confirmed medical diagnosis. Always consult a qualified dermatologist for clinical evaluation.*

**DermaScan AI** is a full-stack **online** dermatology AI platform built with **React 18 + Vite + Tailwind CSS**, styled with the **Radix Colors v3 dark system** (`Sage Dark`, `Jade Dark`, `Amber Dark`, `Ruby Dark`) and **`IBM Plex Sans` / `IBM Plex Mono`** precision typography, powered by a **FastAPI + PyTorch** backend, **Neon Cloud PostgreSQL**, and a **Flutter Android app**. It combines **65+ clinical skin conditions**, **7 dermoscopic pigmented-lesion classes (HAM10000)**, **Zero-Retention Photo Privacy**, an **interactive Body Map & Evolution Tracker**, **4-Tap Pre-Scan Clinical Intake**, a **Voice-First 14-Language Gemini AI Assistant**, a **`6 mm` ABCDE Camera Guide**, and **Doctor-Ready SBAR PDF Reports**.

---

## What's New — Latest Innovations & Production Upgrades

- **Zero-Retention Body Map & Lesion Evolution Tracker (`backend/app/models/tables.py`, `backend/app/routes/body_map.py`, `frontend/src/components/BodyMapTracker.jsx`, `frontend/src/pages/HistoryPage.jsx`):**
  - Interactive **Front / Back SVG body silhouette** inside **History → Body Map & Evolution** where signed-in users drop pins for specific moles or spots.
  - Tracks **ABCDE self-check flags**, **estimated diameter (mm)**, **Fitzpatrick skin tone (`I–VI`)**, **14-day recheck reminders**, and **linked scan evolution trend charts** (Recharts) with strict per-user IDOR isolation (`/api/spots` CRUD).
  - **Zero raw photos are ever stored** — only coordinates, measurements, ABCDE flags, and screening summaries.

- **Multimodal 4-Tap Pre-Scan Clinical Symptom Intake (`frontend/src/components/ClinicalIntakePanel.jsx`, `frontend/src/pages/AnalyzePage.jsx`, `backend/app/routes/analysis.py`, `backend/app/services/analysis_service.py`, `backend/ml/vision_hybrid.py`):**
  - Optional collapsible pre-scan card capturing **Body Area**, **Duration**, **Symptoms** (*Itching, Pain/Tenderness, Bleeding/Oozing, Spreading/Growing, Fever/Warmth*), **Recent Change**, **Fitzpatrick Tone (`I–VI`)**, **Estimated Size (mm)**, and an optional **Body Map pin link**.
  - Context is passed directly into both **Gemini Vision** second-opinion verification and **SBAR red-flag triage**.

- **Voice-First 14-Language Gemini AI Assistant (`frontend/src/pages/AssistantPage.tsx`, `backend/app/services/assistant_service.py`):**
  - Built-in **Web Speech API** controls mapped across all 14 locales: **Mic** voice-to-text input (`SpeechRecognition`) and **Listen / Stop** read-aloud (`speechSynthesis`) on assistant replies.
  - Fast-fail **Gemini 3.x** routing (`gemini-3.5-flash-lite` → `gemini-3.1-flash-lite` → `gemini-3.8-flash` → `gemini-3.6-flash`) with thread-safe `45s` cooldown deprioritization, `thinkingConfig: { thinkingLevel: "low" }`, shared `httpx.Client` connection pooling, multi-part non-thought extraction, automatic `MAX_TOKENS` continuation, and bounded **`38s` backend / `48s` frontend** timeout budgets.
  - Includes persistent **ChatGPT-style per-user saved chats** (`assistant_conversations` / `assistant_messages`), **automatic self-learning memory** (`BotKnowledgeItem`), contextual follow-up chips, and medical prescription refusal guardrails.

- **Live Camera `6 mm` ABCDE Reference Guide & Calm Non-Skin Gate (`frontend/src/components/CameraCapture.jsx`, `frontend/src/components/PhotoQualityCoach.jsx`, `frontend/src/utils/imageQualityCoach.js`, `backend/ml/predict.py`):**
  - Added a toggleable **`6 mm ABCDE Guide: On/Off`** overlay with a dashed reference ring (`6 mm ref • 10–15 cm`) and `A·B·C·D·E` reminder strip inside the centered-frame Rear/Front live camera capture box.
  - Real-time client-side **Photo Quality & Lighting Coach** (`450 ms` HUD sampling, Fitzpatrick I–VI fair lighting thresholds, sharpness, glare, and framing score `0–100`) paired with calm Gate-0 non-skin verification that gently redirects wallpapers/non-skin uploads without alarming banners.

- **Doctor-Ready SBAR Visit Summary, Authenticated PDF & Dermatologist Finder (`frontend/src/pages/ResultsPage.jsx`, `backend/app/services/report_service.py`, `frontend/src/services/api.js`):**
  - Displays a structured **S · B · A · R Clinical Visit Summary** (*Situation, Background, Assessment, Recommendation*), **priority red-flag alerts**, **5 Questions to Ask Your Dermatologist**, a **Track on Body Map** shortcut, and a one-tap **Find Dermatologists Near Me** link.
  - Matching SBAR and visit-prep sections are embedded inside downloadable **multilingual PDF reports**, fetched via authenticated `Bearer` headers (`downloadAnalysisReport`) across Dashboard, History, and Results.

- **Radix Colors v3 Dark System & `IBM Plex` Precision Typography (`frontend/src/index.css`, `frontend/index.html`, `frontend/tailwind.config.js`, `frontend/public/manifest.webmanifest`):**
  - Official **Radix Colors v3** dark scales — **Sage Dark** (`#101211` canvas, `#171918` matte cards, `#373b39` hairline borders), **Jade Dark** (clinical accents & chat bubbles), **Amber Dark** (warnings & disclaimers), and **Ruby Dark** (high-risk alerts & danger actions) — paired with **`IBM Plex Sans`** headings/body and **`IBM Plex Mono`** (`tabular-nums`) for metrics, percentages, and status tags, while preserving all 13 Indic/Urdu font stacks and light mode toggle.
  - Native hardware touch scroll-chaining (`syncTouch: false`, `overscroll-behavior-y: auto`), unobtrusive Back-to-Top behavior on `/assistant`, `RouteErrorBoundary` crash protection, and frosted route-opening visuals (`PageOpeningCurtain`).

- **Zero-Retention Photo Privacy, Public `/privacy` Policy & Account Flow (`frontend/src/pages/PrivacyPage.jsx`, `frontend/src/pages/AuthPage.tsx`, `backend/app/services/otp_service.py`):**
  - Uploaded photos are processed strictly in volatile memory and discarded immediately (`image_path = ""`, `gradcam_path = ""`, public `/uploads` mount removed).
  - Clean single-focus account flow: **Register → Verification Consent → 6-Digit Email OTP** (Port-443 HTTPS relay via Google Apps Script / Brevo / Resend, or IPv4 SMTP fallback locally) **→ Sign In**.
  - Public, login-free **`/privacy`** page (Play Store Data Safety disclosure), portable JSON data export (`GET /api/auth/export`), and instant cascading permanent account deletion (`DELETE /api/auth/account`).
  - Purged unused legacy raw training data (`data/`), legacy uploads, and heavy `1.48 GB` offline LoRA bot files to keep the repo lean.

---

## TRL-5 Readiness & Validation Evidence

> **Declared Readiness Level:** **TRL 5 Complete** — Non-diagnostic educational dermatological screening prototype validated in a relevant integrated cloud environment (**Railway + Neon Cloud PostgreSQL + Port-443 Email OTP + Gemini 3.x**). Clinical deployment (TRL 6–9) remains subject to prospective IEC/IRB human-subject trials and regulatory clearance.

- **Validation Report & Traceability Matrix:** [`docs/TRL5_VALIDATION_REPORT.md`](docs/TRL5_VALIDATION_REPORT.md)
- **ISO 14971-Style Risk & FMEA Register:** [`docs/TRL5_RISK_FMEA.md`](docs/TRL5_RISK_FMEA.md)
- **Machine-Readable Validation Artifact (`19/19` Gates PASS):** [`docs/trl5_validation_report.json`](docs/trl5_validation_report.json) (reproducible via `python scripts/trl5_validation_suite.py`)
- **Deep Operational Readiness Probe:** `GET /api/ready` (verifies live DB connectivity, all 3 FP16 checkpoints, compiled SPA bundle, zero-retention disk cleanliness, security headers, and rate-limiter status)
- **Automated CI Quality Gate:** [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (runs `test_trl5_readiness.py`, `test_otp_auth.py`, `test_hybrid_and_otp_relay.py`, `test_account_settings_privacy.py`, `test_api.py`, plus Vite production build on every push to `main`)
- **Play Store Readiness:** Public `/privacy` disclosure, responsive `390×844` mobile layout, zero-retention photo privacy, and non-diagnostic framing are in place; packaging the live URL as an Android **TWA (`.aab`)** via Bubblewrap and completing Google Play Console's 14-day closed test remain external release steps.

---

## Working Model & App Showcase

| Home & Status | AI Skin Scan Results + Privacy Summary |
| :---: | :---: |
| ![DermaScan AI Home](docs/demo/demo_home.png) | ![DermaScan AI Results](docs/demo/demo_results.png) |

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

# Copy .env.example to .env and configure SMTP / HTTPS Email Relay and GEMINI_API_KEY (optional)
cp .env.example .env

# Launch the server (pre-built frontend/dist is included)
python run.py
```
Open **`http://127.0.0.1:8000`** in your browser.

> **Optional Local Heavy AI Packages:** If you want to run optional training scripts or heavy local utilities on a machine with ≥ 4 GB RAM/GPU, install `pip install -r backend/requirements-optional.txt`.

### Option 2 — Production Deployment on Railway (`2 GB+` RAM, Active Host)
1. Push to `main` — GitHub Actions (`.github/workflows/docker_publish.yml`) automatically builds and publishes **`ghcr.io/abhinivesh07-gif/dermascan-ai:latest`** (multi-stage Node 20 frontend build + Python 3.11 PyTorch backend, `--workers 1`).
2. Create a Railway service from the public image **`ghcr.io/abhinivesh07-gif/dermascan-ai:latest`** on port `8000`.
3. Configure environment variables:
   - `DATABASE_URL` (Neon Cloud PostgreSQL with `sslmode=require`)
   - `SECRET_KEY` (strong random secret)
   - `PORT=8000`, `APP_ENV=production`, `LAZY_LOAD_MODELS=true`, `MAX_CACHED_VISION_MODELS=3`, `TORCH_NUM_THREADS=2`
   - `EMAIL_WEBHOOK_URL` + `EMAIL_WEBHOOK_SECRET` (Port-443 Google Apps Script relay in `docs/google_apps_script_email_relay.gs`, or `BREVO_API_KEY` / `RESEND_API_KEY`)
   - `GEMINI_API_KEY` + `LLM_MODEL_NAME=gemini-3.5-flash-lite`
4. Verify live health at **`/api/ready`** (`"status": "ready"`, `"trl_level": 5`).

### Option 3 — Self-Hosted Docker / Docker Compose (e.g., Oracle Cloud / Linux VPS)
```bash
curl -fsSL https://raw.githubusercontent.com/abhinivesh07-gif/DERMASCAN-/main/deploy/oracle_cloud_setup.sh | bash
```
Or configure `.env` and run `docker compose up -d --build` using [`Dockerfile`](Dockerfile) and [`docker-compose.yml`](docker-compose.yml).

### Option 4 — Android App & Windows 1-Click Installer
- **Android APK:** Download **`DermaScan-AI-Android.apk`** from **[Releases](../../releases/latest)** (supports 65+ clinical & 7 dermoscopic conditions, Rear/Front camera with centered crop, and 14-language guidance).
- **Windows 1-Click:**
  ```powershell
  irm https://raw.githubusercontent.com/abhinivesh07-gif/DERMASCAN-/main/install.ps1 | iex
  ```
  Or double-click **`Install_DermaScan_AI.bat`** / **`Launch_DermaScan_AI.bat`**.

---

## Key Features & API Highlights

- **3-Model PyTorch Vision Pipeline (`24.2 MB` FP16, 3-View Weighted TTA & LRU Caching):**
  1. **Stage-1 Normal-vs-Lesion & OOD Gate (`efficientnet_b0_normal_vs_lesion.pt`):** Combined with Gate-0 non-skin rejection and Fitzpatrick I–VI skin-surface uniformity checks to separate healthy skin, possible lesions, low-quality images, and non-skin photos.
  2. **65-Condition Clinical Model (`efficientnet_b0_clinical.pt`):** Covers Acne, Eczema, Psoriasis, Rosacea, Melanoma, Basal Cell Carcinoma, Squamous Cell Carcinoma, Vitiligo, Ringworm, Scabies, Warts, Impetigo, Cellulitis, Hives, Dermatitis variants, Melasma, Shingles, Fungal infections, and 47 more conditions.
  3. **7-Class HAM10000 Dermoscopic Model (`efficientnet_b0_ham10000.pt`):** Pigmented-lesion classification (`nv`, `mel`, `bkl`, `bcc`, `akiec`, `vasc`, `df`).
- **Zero-Retention Body Map Endpoints (`/api/spots`):**
  - `GET /api/spots` — List owner-scoped Body Map pins with linked scan timelines and recheck status
  - `POST /api/spots` — Create a new pin (coordinates, diameter mm, Fitzpatrick tone, notes, 14-day default recheck)
  - `PATCH /api/spots/{spot_id}` — Update ABCDE flags, measurements, or notes (`403` for non-owners)
  - `DELETE /api/spots/{spot_id}` — Permanently remove a pin
- **Analysis, Clinical Intake & Authenticated SBAR PDF (`/api/analyze`, `/api/history/*`):**
  - `POST /api/analyze` — Accepts image upload + optional `clinical_intake` JSON (body region, duration, symptoms, recent change, Fitzpatrick, diameter mm, `lesion_spot_id`)
  - `GET /api/history` & `GET /api/history/{id}` — Strictly owner-scoped screening summaries with SBAR handover and 5 dermatologist questions
  - `GET /api/history/{id}/report?lang=<code>` — Authenticated multilingual PDF report with SBAR summary & visit prep
- **Email OTP & Account Privacy Endpoints (`/api/auth/*`):**
  - `GET /api/auth/otp/config`, `POST /api/auth/otp/send`, `POST /api/auth/otp/verify` — HMAC-SHA256 hashed 6-digit OTPs via Port-443 HTTPS relay or SMTP
  - `PATCH /api/auth/profile`, `POST /api/auth/change-password`, `GET /api/auth/export`, `DELETE /api/auth/account` — Full user privacy controls
- **Voice-First AI Assistant & Saved Chats (`/api/assistant/*`):**
  - `POST /api/assistant/chat` — Gemini 3.x fast-fail chat with scan context, self-learning memory, and medical safety guardrails
  - `GET /api/assistant/conversations` & `GET / PATCH / DELETE /api/assistant/conversations/{id}` — Per-user saved chat threads
  - `GET / POST / DELETE /api/assistant/memories` — Persistent user-taught facts
- **14 Languages + Multilingual PDF Reports:**
  - **English (`en`), Tamil (`ta`), Hindi (`hi`), Telugu (`te`), Malayalam (`ml`), Kannada (`kn`), Bengali (`bn`), Marathi (`mr`), Gujarati (`gu`), Punjabi (`pa`), Odia (`or`), Assamese (`as`), Urdu (`ur`), and Kashmiri (`ks`)**.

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
DERMASCAN-/
├── .github/workflows/
│   ├── ci.yml                       # TRL-5 CI verification gate (pytest + Vite build)
│   └── docker_publish.yml           # Auto-builds & publishes GHCR Docker image for Railway
├── backend/
│   ├── requirements.txt             # Lean CPU-only PyTorch production deps
│   ├── requirements-optional.txt    # Optional training / heavy utility deps
│   ├── app/
│   │   ├── config.py                # Env-driven flags (LAZY_LOAD_MODELS, SMTP/Webhook OTP, rate limiting)
│   │   ├── main.py                  # FastAPI entrypoint + security headers + rate limiter + SPA host
│   │   ├── database/db.py           # SQLAlchemy PostgreSQL (Neon SSL) & SQLite engine
│   │   ├── models/tables.py         # Users, Analyses, Predictions, LesionSpot, AssistantConversations/Messages, OtpChallenges, BotKnowledgeItem
│   │   ├── routes/                  # analysis.py, body_map.py, assistant.py, users.py, system.py, hybrid.py, mlops.py
│   │   ├── schemas/schemas.py       # Pydantic request/response models (incl. intake, SBAR, doctor questions)
│   │   └── services/                # analysis_service.py, assistant_service.py, otp_service.py, report_service.py, hybrid_service.py, mlops_service.py
│   ├── ml/
│   │   ├── predict.py               # Lazy-loaded 3-model PyTorch engine + 3-view TTA + Gate-0 non-skin + normal-skin verification
│   │   ├── vision_hybrid.py         # Gemini 3.x multimodal vision verifier (accepts clinical_intake, Lite-first fallback)
│   │   ├── gradcam.py               # Deferred-import Grad-CAM visual explanation generator
│   │   ├── preprocess.py            # OpenCV quality check + Fitzpatrick I-VI skin-surface uniformity analyzer
│   │   └── condition_translations.py # Loader for 589 KB 14-language condition & prompt pack
│   ├── assets/
│   │   ├── condition_translations_14lang.json.gz  # 14-language clinical data pack
│   │   └── fonts/                   # Indic/Unicode PDF fonts (NirmalaUI)
│   └── saved_model/                 # Trained FP16 EfficientNet-B0 models (24.2 MB) + evaluation plots
├── frontend/                        # React 18 + Vite + Tailwind + Radix Colors v3 + IBM Plex + 14-language i18n
│   ├── index.html                   # Google Fonts (IBM Plex Sans & Mono), dark boot script & favicons
│   ├── public/                      # favicon.ico, icon-192.png, icon-512.png, app-icon.png, manifest.webmanifest, sw.js
│   ├── src/
│   │   ├── index.css                # Radix Sage/Jade/Amber/Ruby dark system, IBM Plex tokens & scroll-chaining rules
│   │   ├── App.jsx                  # Login-first gate, public /privacy route, RouteErrorBoundary & PageOpeningCurtain
│   │   ├── utils/                   # imageQualityCoach.js (client-side CV sharpness, lighting/glare & framing coach)
│   │   ├── services/api.js          # Authenticated API client, AbortController timeouts & Blob PDF downloader
│   │   ├── components/              # BodyMapTracker, ClinicalIntakePanel, CameraCapture (6mm ABCDE guide), AuthenticMotionProvider, Layout, PhotoQualityCoach
│   │   ├── pages/                   # Home, Dashboard, Analyze, Results (SBAR), Knowledge, Assistant (Voice + Saved Chats), History (Body Map tab), Auth, Privacy, About, MLOps
│   │   └── locales/                 # 14 clean online language JSON bundles
│   └── dist/                        # Pre-built production bundle
├── deploy/oracle_cloud_setup.sh     # Optional self-hosted Ubuntu Docker installer
├── docs/                            # TRL-5 reports, FMEA, validation JSON, Apps Script relay & demo screenshots
├── mobile/                          # Flutter Android app (Rear/Front camera, centered crop & adaptive icons)
├── scripts/trl5_validation_suite.py # Reproducible TRL-5 validation runner
├── tests/                           # Automated pytest suites (v2 innovations, TRL-5, API, OTP, privacy, normal skin)
├── Dockerfile                       # Multi-stage production container (Node 20 + Python 3.11, --workers 1)
├── docker-compose.yml               # Self-hosted Docker Compose config
└── run.py                           # Single-command cross-platform server launcher
```

---

## Automated Test Suites

Run the core v2 innovations, TRL-5 readiness, API, Email OTP, hybrid relay, privacy, and normal-skin/saved-chat tests:
```bash
pytest tests/test_innovations_v2.py tests/test_trl5_readiness.py tests/test_api.py tests/test_hybrid_and_otp_relay.py tests/test_normal_skin_and_saved_chats.py tests/test_otp_auth.py tests/test_account_settings_privacy.py -v
```

---

## Dataset Citations & License
- **HAM10000:** Tschandl, P., Rosendahl, C., & Kittler, H. (2018). *Scientific Data*, 5, 180161. DOI: `10.7910/DVN/DBW86T` (CC BY-NC 4.0).
- **Fitzpatrick17k:** Groh, M. et al. (2021). *Evaluating Deep Neural Networks Trained on Clinical Images in Dermatology with the Fitzpatrick 17k Dataset.* CVPR Workshop.
- **PAD-UFES-20:** Pacheco, A. G. C. et al. (2020). *Data in Brief*, 32, 106221.
- **SCIN:** Ward, A. et al. (2024). *Google Research Skin Condition Image Network.*
