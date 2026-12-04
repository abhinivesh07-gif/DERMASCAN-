# DermaScan AI — Offline 65+ Condition Skin AI & 14-Language Personal Assistant

> **Medical Safety Disclaimer:** *DermaScan AI is an educational and research-grade AI screening tool and is **not** a substitute for professional medical diagnosis or treatment. Predictions may be inaccurate and never represent a confirmed medical diagnosis. Always consult a qualified dermatologist for clinical evaluation.*

**DermaScan AI** is a complete, **100% offline-first** full-stack dermatology AI application (Web App, Windows Desktop App, and Flutter Android App) supporting **65+ clinical skin conditions**, **7 dermoscopic pigmented-lesion categories (HAM10000)**, **Stage-1 Normal-vs-Lesion screening**, **Grad-CAM visual explainability**, **14 languages** with plain-language disease names & symptoms, and a fine-tuned **INT8 Offline Personal AI Bot** (`Qwen2.5-1.5B-Instruct` LoRA + `NLLB-200` 14-language offline bridge).

---

## Working Model & Live App Demo

| Home & Offline Status | AI Skin Scan Results + Grad-CAM Heatmap |
| :---: | :---: |
| ![DermaScan AI Home](docs/demo/demo_home.png) | ![DermaScan AI Results with Grad-CAM](docs/demo/demo_results.png) |

| 14-Language Plain-Language Disease & Symptom Guide (Tamil Demo) | Personal AI Assistant (14 Languages • Offline ChatGPT/Claude Style) |
| :---: | :---: |
| ![14-Language Knowledge Centre](docs/demo/demo_knowledge_ta.png) | ![Offline Personal AI Assistant](docs/demo/demo_assistant.png) |

| Offline Analytics Dashboard & Trends |
| :---: |
| ![DermaScan AI Dashboard](docs/demo/demo_dashboard.png) |

### Trained Model Confusion Matrices (Held-Out Independent Test Sets)

| 65-Condition Clinical Model (`2,833` Unseen Test Images) | 7-Class HAM10000 Dermoscopic Model (`1,431` Unseen Test Images) |
| :---: | :---: |
| ![65-Condition Confusion Matrix](backend/saved_model/clinical_confusion_matrix.png) | ![HAM10000 Confusion Matrix](backend/saved_model/confusion_matrix.png) |

---

## Install DermaScan AI (For Everyone)

### Option 1 — Android App (Direct APK Install • `20.16 MB`)
1. Open the **[Releases](../../releases/latest)** page and download **`DermaScan-AI-Android.apk`** (`arm64-v8a`, `20.16 MB`).
2. Tap the downloaded APK on your Android phone (allow *Install unknown apps* if prompted).
3. Launch **DermaScan AI** — supports 65+ clinical & 7 dermoscopic conditions, live camera/gallery scan, Grad-CAM heatmap, symptoms & next steps, and offline diagnosis guide.

### Option 2 — Windows Desktop App (1-Click Installer)
**Fastest (1-Line PowerShell Install — creates Desktop & Start Menu App Shortcuts):**
```powershell
irm https://raw.githubusercontent.com/abhinivesh07-gif/DERMASCAN-/main/install.ps1 | iex
```

**Or Download ZIP / Clone and Double-Click:**
1. Clone or download this repository.
2. Double-click **`Install_DermaScan_AI.bat`** — automatically creates `.venv`, installs dependencies, downloads the optional `1.47 GB` INT8 Personal Bot weights from GitHub Releases, adds **Desktop & Start Menu shortcuts**, and opens DermaScan AI as a standalone desktop app window.
3. Reopen anytime from your Desktop icon or **`Launch_DermaScan_AI.bat`**.

### Option 3 — macOS / Linux / Developer Launch
```bash
git clone https://github.com/abhinivesh07-gif/DERMASCAN-.git
cd DERMASCAN-
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt

# Optional: download the 1.47 GB INT8 Offline Personal Bot weights from Releases
python backend/ml/download_personal_bot.py

# Launch 100% offline (pre-built frontend/dist is already included!)
python run.py
```
Open **`http://127.0.0.1:8000`** (or click **Install App** in Chrome/Edge to install as an offline PWA).

---

## Key Features

- **100% Offline Parity Across All 5 Core Pages:** **Analyze**, **Dashboard**, **Knowledge**, **Assistant**, and **History** (plus **Results** and **PDF Reports**) work identically with Wi-Fi turned off (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, zero external CDNs or API keys required).
- **3-Model Local PyTorch Vision Pipeline (`24.2 MB` fp16):**
  1. **Stage-1 Normal-vs-Lesion Gate (`efficientnet_b0_normal_vs_lesion.pt`):** Separates healthy skin, possible lesions, and unsuitable/non-skin images.
  2. **65-Condition Clinical Model (`efficientnet_b0_clinical.pt`):** Supports Acne, Eczema, Psoriasis, Rosacea, Melanoma, Basal Cell Carcinoma, Squamous Cell Carcinoma, Vitiligo, Ringworm, Scabies, Warts, Impetigo, Cellulitis, Urticaria/Hives, Seborrheic/Contact/Atopic Dermatitis, Melasma, Alopecia Areata, Folliculitis, Boils, Cold Sores, Shingles, Chickenpox, Molluscum Contagiosum, Tinea Versicolor, Athlete's Foot, Nail Fungus, Pityriasis Rosea, Lichen Planus, and 37 additional common & rare dermatological conditions.
  3. **7-Class HAM10000 Dermoscopic Model (`efficientnet_b0_ham10000.pt`):** Pigmented-lesion classification (`nv`, `mel`, `bkl`, `bcc`, `akiec`, `vasc`, `df`).
- **Uncertainty & Out-of-Distribution (OOD) Guardrail:** Temperature scaling + 1280-D cosine-similarity class prototypes (`ood_min_cosine = 0.3872`) + predictive entropy flag unknown or unsupported conditions as **`INCONCLUSIVE`** instead of forcing a wrong guess.
- **14 Languages with Easy Plain-Language Disease Names & Symptoms:**
  - Full UI, plain-language disease names (`simple_name`), descriptions, symptoms, possible causes, how dermatologists confirm diagnosis, recommended next steps, urgent warning signs, and downloadable Unicode PDF reports in:
    **English (`en`), Tamil (`ta`), Hindi (`hi`), Telugu (`te`), Malayalam (`ml`), Kannada (`kn`), Bengali (`bn`), Marathi (`mr`), Gujarati (`gu`), Punjabi (`pa`), Odia (`or`), Assamese (`as`), Urdu (`ur`), and Kashmiri (`ks`)**.
  - Stored offline in a single compressed **`589 KB`** pack (`backend/assets/condition_translations_14lang.json.gz`).
- **Trained Offline Personal AI Bot (ChatGPT / Claude Style in 14 Languages):**
  - Fine-tuned **`Qwen2.5-1.5B-Instruct` + DermaScan PEFT LoRA** quantized to per-channel **INT8 (`1.47 GB`)** + offline **`facebook/nllb-200-distilled-600M`** neural translation bridge.
  - Answers **both** dermatology / scan-result questions (grounded with verified offline RAG facts) and general/off-topic prompts, remembers user-taught facts via **Teach My Personal Bot** (SQLite), and enforces localized prescription/dosage refusal safety guardrails.

---

## Independent Held-Out Evaluation Metrics (Real, Unfabricated)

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

## Architecture Overview

```text
DERMASCAN/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI server + GZipMiddleware + offline SPA hosting
│   │   ├── routes/                  # analysis.py, assistant.py, system.py, users.py, hybrid.py, mlops.py
│   │   ├── services/                # analysis_service.py, assistant_service.py, report_service.py (PDF)
│   │   └── models/                  # SQLite SQLAlchemy tables (users, analyses, predictions, bot memories)
│   ├── ml/
│   │   ├── predict.py               # 3-model PyTorch inference + T-scaling + OOD cosine guardrail
│   │   ├── gradcam.py               # Explainable AI Grad-CAM overlay generator
│   │   ├── preprocess.py            # OpenCV sharpness/brightness/contrast quality gate
│   │   ├── personal_bot.py          # Offline INT8 Qwen2.5-1.5B + LoRA inference engine
│   │   ├── offline_translator.py    # Offline NLLB-200 14-language Markdown-preserving bridge
│   │   ├── condition_translations.py # Offline loader for 589 KB 14-language plain-language pack
│   │   └── download_personal_bot.py # One-command Release asset downloader for INT8 bot weights
│   ├── assets/
│   │   ├── condition_translations_14lang.json.gz  # 589 KB 14-language condition & symptom pack
│   │   └── fonts/                   # Offline Indic/Unicode PDF fonts (NirmalaUI)
│   └── saved_model/                 # Trained fp16 EfficientNet-B0 models (24.2 MB) + metrics
├── frontend/                        # React 18 + Vite (code-split) + Tailwind + 14-language i18n + PWA sw.js
│   └── dist/                        # Pre-built offline production bundle (zero Node.js needed at runtime)
├── mobile/                          # Flutter Android app (65+ conditions, camera, Grad-CAM, offline guide)
├── docs/demo/                       # Working app demo screenshots
├── tests/                           # Strict socket-blocked & DNS-blocked offline verification suites
├── Install_DermaScan_AI.bat         # 1-Click Windows App Installer (Desktop + Start Menu shortcuts)
├── Launch_DermaScan_AI.bat          # Standalone Chrome/Edge desktop app launcher
├── install.ps1                      # 1-Line remote Windows installer
└── run.py                           # Single-command cross-platform offline server launcher
```

---

## Automated Offline Verification

All 8 end-to-end tests run with **all external TCP sockets and DNS lookups hard-blocked**:
```bash
pytest tests/test_offline_5pages_14lang.py tests/test_offline_mode.py tests/test_14lang_bot_and_symptoms.py tests/test_personal_bot.py -v
```

---

## Dataset Citations & License
- **HAM10000:** Tschandl, P., Rosendahl, C., & Kittler, H. (2018). *Scientific Data*, 5, 180161. DOI: `10.7910/DVN/DBW86T` (CC BY-NC 4.0).
- **Fitzpatrick17k:** Groh, M. et al. (2021). *Evaluating Deep Neural Networks Trained on Clinical Images in Dermatology with the Fitzpatrick 17k Dataset.* CVPR Workshop.
- **PAD-UFES-20:** Pacheco, A. G. C. et al. (2020). *Data in Brief*, 32, 106221.
- **SCIN:** Ward, A. et al. (2024). *Google Research Skin Condition Image Network.*
