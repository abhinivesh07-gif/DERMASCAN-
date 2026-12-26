# DermaScan AI

**Online AI Skin Screening, Zero-Retention Body Map & 14-Language Voice Dermatology Assistant**

**[Launch Live App](https://dermascan-ai-production-acc80431.up.railway.app)** · **[Privacy Policy](https://dermascan-ai-production-acc80431.up.railway.app/privacy)** · **[Readiness Probe (`/api/ready`)](https://dermascan-ai-production-acc80431.up.railway.app/api/ready)** · **[TRL-5 Report](docs/TRL5_VALIDATION_REPORT.md)**

> **Medical Safety Notice:** DermaScan AI is an educational, non-diagnostic skin screening and dermatologist visit-preparation tool. It is **not** a medical device, does not confirm diagnoses or prescribe treatments, and is not a substitute for an in-person evaluation by a qualified dermatologist.

---

## Core Capabilities

| Feature | Highlights |
| :--- | :--- |
| **Dual-Mode & Open-Vocabulary Skin Vision AI** | Dual-layer matching across **950 skin conditions**: local 72-class vision models (65 Clinical + 7 HAM10000 FP16 EfficientNet-B0 with 3-view TTA) + Stage-1 Normal-vs-Lesion screening, **cultural/surface-marking guard** (chandanam, tilak, vibhuti, kumkum, haldi, cosmetics), anti-hallucination **Gemini 3.x Open-Vocabulary Vision** resolving recognized conditions outside the 100 core classes directly against the full catalog (with ICD-10-CM hints), calm non-skin rejection, and Grad-CAM spatial focus. |
| **950-Condition Skin Disease Encyclopedia** | **950 unique dermatology conditions** (`7` dermoscopic, `63` clinical, `28` reference, `852` expanded catalog; `259.6 KB` gzipped seed) powered by **NIH NLM ICD-10-CM**, **NIH NLM Conditions**, **NIH MedlinePlus**, and **Wikipedia CC-BY-SA**. Features server-backed search & pagination (`GET /api/diseases`, `GET /api/diseases/{code}`, `POST /api/diseases/{code}/refresh`), ICD-10-CM badges, doctor diagnostic methods, differentials, self-care, urgent red flags, **on-demand 24h daily live auto-refresh** + manual **Refresh Live** button, and 85+ English/Indian lay synonyms (`safed daag`, `daad`, `khujli`, `ghamauri`, etc.) grounded into the AI Assistant. |
| **Zero-Retention Photo Privacy** | Uploaded photos are analyzed strictly in volatile memory and discarded immediately (`stored_user_images: 0`, `/uploads` disabled, strict per-account ownership, and a public `/privacy` disclosure). |
| **Zero-Retention Body Map & Evolution** | Interactive Front/Back SVG map (`/history?tab=bodymap`) tracking coordinates, ABCDE flags, diameter (mm), 14-day recheck reminders, and Recharts evolution timelines without storing raw photos. |
| **4-Tap Pre-Scan Clinical Intake** | Optional body area, duration, symptoms, recent change, Fitzpatrick tone (`I–VI`), size (`mm`), and Body Map pin link fed into Gemini Vision and red-flag triage. |
| **Live Camera `6 mm` ABCDE Guide** | Rear/front centered-frame capture with real-time sharpness, lighting, and framing HUD plus a toggleable `6 mm` visual reference reticle. |
| **Doctor-Ready SBAR & PDF Reports** | Structured `S · B · A · R` visit summary, 5 tailored dermatologist questions, Nearby Dermatologist Finder, and resilient Docker-packaged 14-language PDF downloads featuring Zero-Retention Privacy disclosure and clinical differentials. |
| **DermaScan Chitti (Live Web, Voice & File AI)** | Gemini 3.5 Flash-Lite with **real-time Live Web Search & Cited Sources** (Google News RSS + Wikipedia + NIH MedlinePlus + NIH PubMed — auto-updated day by day, clickable **Live Web Sources** chips, Web Search toggle, optional Tavily/Serper keys & native Google Search grounding), **950-condition grounded RAG** (ICD-10-CM, diagnostic methods, differentials & red flags), saved per-user chats, self-learning memory, **in-memory photo/PDF/DOCX/text Q&A**, and **universal voice input** (`SpeechRecognition` + `MediaRecorder` fallback) across English + 13 Indian languages. |
| **Radix Dark UI & Precision Typography** | Official Radix Colors v3 dark scales (`Sage`, `Jade`, `Amber`, `Ruby`) paired with `IBM Plex Sans` & `IBM Plex Mono`, light-mode toggle, viewport-portaled Delete & Condition Dossier modals, native mobile touch scrolling, and `RouteErrorBoundary`. |
| **Secure Account, Google Sign-In & Email-OTP Reset** | Register → Verification Consent → 6-Digit Email OTP (HTTPS Port-443 relay) → Sign In, optional **Firebase Google Sign-In & Account Linking**, **6-digit Email-OTP password reset**, plus portable JSON data export and instant cascading account deletion. |

---

## App Showcase

| Home & Live Status | Skin Scan Results & Privacy Summary |
| :---: | :---: |
| ![DermaScan AI Home](docs/demo/demo_home.png) | ![DermaScan AI Results](docs/demo/demo_results.png) |

| 14-Language Knowledge Centre (Tamil Demo) | Voice-First AI Assistant |
| :---: | :---: |
| ![14-Language Knowledge Centre](docs/demo/demo_knowledge_ta.png) | ![Personal AI Assistant](docs/demo/demo_assistant.png) |

| Analytics Dashboard & Trends |
| :---: |
| ![DermaScan AI Dashboard](docs/demo/demo_dashboard.png) |

### Held-Out Model Confusion Matrices

| 65-Condition Clinical Model (`2,833` Test Images) | 7-Class HAM10000 Model (`1,431` Test Images) |
| :---: | :---: |
| ![65-Condition Confusion Matrix](backend/saved_model/clinical_confusion_matrix.png) | ![HAM10000 Confusion Matrix](backend/saved_model/confusion_matrix.png) |

---

## Independent Held-Out Model Metrics

**65-Condition Clinical Model (`efficientnet_b0_clinical_50plus_v2.0`)** — `19,825` training images / `14,753` disjoint groups, temperature-calibrated ($T = 1.0602$):

| Top-1 | Top-3 | Top-5 | Fitzpatrick I–II | Fitzpatrick III–IV | Fitzpatrick V–VI |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **53.44%** | **74.55%** | **82.10%** | **51.41%** | **54.17%** | **51.67%** |

**7-Class Dermoscopic Model (HAM10000)** — `1,431` unseen test images / `1,067` disjoint lesions:

| Accuracy | Weighted F1 | Macro F1 | ECE ($T = 0.9632$) |
| :---: | :---: | :---: | :---: |
| **82.04%** | **81.93%** | **66.05%** | **0.0392** |

---

## TRL-5 Validation & Security

- **Declared Level:** **TRL 5 Complete** — validated in an integrated cloud environment (Railway + Neon PostgreSQL + Port-443 Email OTP + Gemini 3.x).
- **Documentation:** [`TRL5_VALIDATION_REPORT.md`](docs/TRL5_VALIDATION_REPORT.md) · [`TRL5_RISK_FMEA.md`](docs/TRL5_RISK_FMEA.md) · [`trl5_validation_report.json`](docs/trl5_validation_report.json) (`19/19` gates PASS)
- **Automated CI & Image Publishing:** [`.github/workflows/ci.yml`](.github/workflows/ci.yml) · [`.github/workflows/docker_publish.yml`](.github/workflows/docker_publish.yml)
- **Play Store Readiness:** Public `/privacy` page, zero-retention architecture, `390×844` mobile layout, and non-diagnostic educational framing are live.

---

## Tech Stack & Structure

`React 18` · `Vite` · `Tailwind CSS` · `Radix Colors v3` · `IBM Plex` · `FastAPI` · `PyTorch` · `Neon PostgreSQL` · `Firebase Auth` · `Gemini 3.5 Flash-Lite` · `Live Web Search (News/Wiki/NIH)` · `Docker` · `PWA / Android TWA`

```text
DERMASCAN-/
├── .github/workflows/      # CI verification gate & GHCR Docker image publishing
├── backend/
│   ├── app/                # FastAPI routes (analysis, body_map, assistant, users, hybrid, mlops, system) & services
│   ├── ml/                 # 3-model PyTorch engine, 3-view TTA, Grad-CAM, Gemini 3.x open-vocab vision & 950-disease harvester
│   ├── assets/             # Compressed 950-condition catalog (skin_disease_catalog.json.gz), 14-lang data & Unicode PDF fonts
│   └── saved_model/        # FP16 EfficientNet-B0 checkpoints (24.2 MB) & evaluation artifacts
├── frontend/               # React 18 SPA (Radix Dark UI, Body Map, Clinical Intake, Voice Assistant, /privacy)
├── mobile/                 # Flutter Android companion app
├── docs/                   # TRL-5 validation reports, FMEA, Apps Script relay & demo screenshots
├── scripts/                # Reproducible TRL-5 validation suite
├── tests/                  # Automated pytest suites
├── Dockerfile              # Multi-stage production container (Node 20 + Python 3.11 + 14-lang PDF locales)
└── run.py                  # Local server launcher
```

---

### Skin Disease Encyclopedia API

- `GET /api/diseases?q=&group=all&tier=all&urgency=all&limit=30&offset=0&lang=en` — Ranked server-backed search, group/tier/urgency filters, and pagination across all 950 conditions.
- `GET /api/diseases/{code}?lang=en&auto_refresh=true` — Full clinical monograph with ICD-10-CM codes, diagnostic methods, differentials, self-care, red flags, and automatic 24h daily live refresh (`DISEASE_LIVE_REFRESH_TTL_HOURS=24`).
- `POST /api/diseases/{code}/refresh` — Forces an immediate live refresh from NIH MedlinePlus / PubMed / Wikipedia and persists updates to the `skin_conditions` table.
- `GET /api/knowledge` — Backwards-compatible knowledge summary now also exposing `expanded_catalog_count` and `total_catalog_diseases`.

---

## Local Development

```bash
git clone https://github.com/abhinivesh07-gif/DERMASCAN-.git && cd DERMASCAN-
pip install -r backend/requirements.txt
cp .env.example .env
python run.py
```

Open **`http://127.0.0.1:8000`**. Run the test suite with:

```bash
pytest tests/test_disease_catalog.py tests/test_web_search_assistant.py tests/test_firebase_google_auth.py tests/test_non_skin_and_quality_sync.py tests/test_pwa_store_readiness.py tests/test_trl5_readiness.py tests/test_otp_auth.py tests/test_hybrid_and_otp_relay.py tests/test_account_settings_privacy.py tests/test_api.py -v
```

---

## Dataset Citations

- **HAM10000:** Tschandl, P., Rosendahl, C., & Kittler, H. (2018). *Scientific Data*, 5, 180161. DOI: `10.7910/DVN/DBW86T` (CC BY-NC 4.0).
- **Fitzpatrick17k:** Groh, M. et al. (2021). *Evaluating Deep Neural Networks Trained on Clinical Images in Dermatology.* CVPR Workshop.
- **PAD-UFES-20:** Pacheco, A. G. C. et al. (2020). *Data in Brief*, 32, 106221.
- **SCIN:** Ward, A. et al. (2024). *Google Research Skin Condition Image Network.*
- **NIH NLM Clinical Tables (ICD-10-CM & Conditions):** U.S. National Library of Medicine open public APIs (`clinicaltables.nlm.nih.gov`).
- **NIH MedlinePlus Health Topics & PubMed:** U.S. National Library of Medicine (`wsearch.nlm.nih.gov` / `eutils.ncbi.nlm.nih.gov`).
- **Wikipedia Dermatology Corpus:** Wikipedia Action API (`en.wikipedia.org`, CC BY-SA 4.0).
