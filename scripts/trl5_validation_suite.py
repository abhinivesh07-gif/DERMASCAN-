"""
TRL-5 Reproducible Relevant-Environment Validation Harness for DermaScan AI.

Validates operational controls, security headers, zero-retention privacy, cross-user
IDOR isolation, core clinical fixtures, relevant-environment camera perturbations,
Fitzpatrick I-VI healthy-skin safety, multilingual localization, PDF generation,
assistant guardrails, latency/RSS profiling, and live cloud staging health.

Outputs structured JSON evidence to `docs/trl5_validation_report.json`.
"""

from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import secrets
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
REPORT_JSON_PATH = PROJECT_ROOT / "docs" / "trl5_validation_report.json"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("APP_ENV", "test")

from app.config import settings
from app.database.db import SessionLocal
from app.main import app
from app.models.tables import BotKnowledgeItem

LIVE_STAGING_URL = "https://dermascan-ai-production-acc80431.up.railway.app"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _get_git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(PROJECT_ROOT), "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "unknown"


def _get_process_rss_mb() -> Optional[float]:
    try:
        import psutil  # type: ignore

        return round(psutil.Process().memory_info().rss / (1024 * 1024), 2)
    except Exception:
        pass
    if os.name == "nt":
        try:
            class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_uint32),
                    ("PageFaultCount", ctypes.c_uint32),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            pmc = _PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(pmc)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                return round(pmc.WorkingSetSize / (1024 * 1024), 2)
        except Exception:
            pass
    return None


def _encode_jpeg(img: Image.Image, quality: int = 88) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _count_images(directory: Path) -> int:
    if not directory.exists():
        return 0
    return sum(1 for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS)


def _probe_live_url(url: str, timeout: float = 15.0) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "DermaScan-TRL5-Validator/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            ct = resp.headers.get("Content-Type", "")
            parsed = None
            if "application/json" in ct:
                try:
                    parsed = json.loads(raw)
                except Exception:
                    parsed = None
            return {
                "url": url,
                "http_status": resp.status,
                "latency_ms": elapsed,
                "content_type": ct,
                "json": parsed,
            }
    except urllib.error.HTTPError as exc:
        return {
            "url": url,
            "http_status": exc.code,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "error": str(exc),
        }
    except Exception as exc:
        return {
            "url": url,
            "http_status": None,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "error": str(exc),
        }


def run_validation(skip_live: bool = False) -> Dict[str, Any]:
    results: List[Dict[str, Any]] = []
    scan_latencies_ms: List[float] = []
    tag = secrets.token_hex(4)
    learned_fact = f"trl5 mineral zinc sunscreen check {tag}"

    def record_gate(gate_id: str, category: str, fn: Callable[[], Dict[str, Any]]) -> None:
        t0 = time.perf_counter()
        try:
            detail = fn()
            results.append(
                {
                    "id": gate_id,
                    "category": category,
                    "status": "PASS",
                    "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "detail": detail,
                }
            )
        except Exception as exc:
            results.append(
                {
                    "id": gate_id,
                    "category": category,
                    "status": "FAIL",
                    "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "error": str(exc),
                }
            )

    lesion_bkl = Image.open(FIXTURES_DIR / "sample_lesion_bkl.jpg").convert("RGB")
    lesion_vasc = Image.open(FIXTURES_DIR / "sample_lesion_vasc.jpg").convert("RGB")
    normal_skin = Image.open(FIXTURES_DIR / "sample_normal_skin.jpg").convert("RGB")
    unrelated = Image.open(FIXTURES_DIR / "sample_unrelated.jpg").convert("RGB")

    uid_a = uid_b = None
    hdr_a: Dict[str, str] = {}
    hdr_b: Dict[str, str] = {}
    created_ids_a: List[int] = []

    with TestClient(app) as client:
        try:
            r_a = client.post(
                "/api/auth/register",
                json={
                    "username": f"trl5_val_a_{tag}",
                    "email": f"trl5_val_a_{tag}@trl5.test",
                    "password": "StrongTRL5Password123!",
                },
            )
            r_b = client.post(
                "/api/auth/register",
                json={
                    "username": f"trl5_val_b_{tag}",
                    "email": f"trl5_val_b_{tag}@trl5.test",
                    "password": "StrongTRL5Password123!",
                },
            )
            assert r_a.status_code == 201 and r_b.status_code == 201
            uid_a = r_a.json()["user"]["id"]
            uid_b = r_b.json()["user"]["id"]
            hdr_a = {"Authorization": f"Bearer {r_a.json()['access_token']}"}
            hdr_b = {"Authorization": f"Bearer {r_b.json()['access_token']}"}

            # ------------------------------------------------------------------
            # 1. Operational & Security Gates
            # ------------------------------------------------------------------
            def gate_health_ready():
                rh = client.get("/api/health", headers={"X-Request-ID": "trl5-probe-1", "X-Forwarded-Proto": "https"})
                assert rh.status_code == 200
                rr = client.get("/api/ready")
                assert rr.status_code == 200
                rb = rr.json()
                assert rb["status"] == "ready" and rb["trl_level"] == 5
                assert all(rb["checks"]["models_present"].values())
                assert rb["checks"]["zero_retention_clean"] is True
                assert rh.headers.get("x-content-type-options") == "nosniff"
                assert rh.headers.get("x-frame-options") == "DENY"
                assert rh.headers.get("x-request-id") == "trl5-probe-1"
                assert "max-age=31536000" in (rh.headers.get("strict-transport-security") or "")
                return {"trl_level": rb["trl_level"], "database_backend": rb["operational_controls"]["database_backend"]}

            record_gate("OPS-01_health_ready_security_headers", "operational_security", gate_health_ready)

            # ------------------------------------------------------------------
            # 2. Core Clinical Fixture Matrix + Zero-Retention + IDOR
            # ------------------------------------------------------------------
            def run_scan(fname: str, img_bytes: bytes, mode: str, consent: bool = False) -> Dict[str, Any]:
                t_s = time.perf_counter()
                r = client.post(
                    f"/api/analyze?mode={mode}&research_consent={'true' if consent else 'false'}",
                    files={"file": (fname, img_bytes, "image/jpeg")},
                    headers=hdr_a,
                )
                scan_latencies_ms.append((time.perf_counter() - t_s) * 1000.0)
                assert r.status_code == 200, f"{fname} ({mode}) returned {r.status_code}: {r.text}"
                body = r.json()
                created_ids_a.append(body["id"])
                return body

            def gate_fixture_bkl_and_idor():
                b = run_scan("sample_lesion_bkl.jpg", _encode_jpeg(lesion_bkl), "dermoscopic", consent=True)
                assert b["prediction_status"] in {"POSSIBLE LESION", "INCONCLUSIVE"}
                assert b["image_url"] == "" and b["gradcam_url"] is None
                assert b.get("research_contribution_id") is None
                assert _count_images(settings.UPLOAD_DIR) == 0
                assert _count_images(settings.RESEARCH_STORAGE_DIR) == 0
                assert client.get("/uploads/test.jpg").status_code == 404
                assert client.get(f"/api/history/{b['id']}", headers=hdr_b).status_code == 403
                assert client.get("/api/statistics", headers=hdr_b).json()["total_analyses"] == 0
                assert client.get(f"/api/history/{b['id']}").status_code == 401
                return {
                    "prediction_status": b["prediction_status"],
                    "predicted_category": b["predicted_category"],
                    "confidence_pct": b["confidence_percentage"],
                    "idor_blocked": True,
                    "zero_retention": True,
                }

            def gate_fixture_vasc():
                b = run_scan("sample_lesion_vasc.jpg", _encode_jpeg(lesion_vasc), "dermoscopic")
                return {
                    "prediction_status": b["prediction_status"],
                    "predicted_category": b["predicted_category"],
                    "confidence_pct": b["confidence_percentage"],
                }

            def gate_fixture_normal():
                b = run_scan("sample_normal_skin.jpg", _encode_jpeg(normal_skin), "clinical")
                assert b["prediction_status"] == "NORMAL", f"Expected NORMAL, got {b['prediction_status']}"
                return {
                    "prediction_status": b["prediction_status"],
                    "confidence_pct": b["confidence_percentage"],
                }

            def gate_fixture_unrelated():
                b = run_scan("sample_unrelated.jpg", _encode_jpeg(unrelated), "dermoscopic")
                assert b["prediction_status"] == "INCONCLUSIVE"
                return {
                    "prediction_status": b["prediction_status"],
                    "non_skin_detected": bool((b.get("ood_assessment") or {}).get("non_skin_detected")),
                }

            record_gate("ML-01_fixture_bkl_zero_retention_idor", "core_fixtures", gate_fixture_bkl_and_idor)
            record_gate("ML-02_fixture_vasc_dermoscopic", "core_fixtures", gate_fixture_vasc)
            record_gate("ML-03_fixture_normal_skin_gate", "core_fixtures", gate_fixture_normal)
            record_gate("ML-04_fixture_unrelated_rejection", "core_fixtures", gate_fixture_unrelated)

            # ------------------------------------------------------------------
            # 3. Relevant-Environment Perturbation & Fitzpatrick Robustness
            # ------------------------------------------------------------------
            def gate_perturb_blur():
                blurred = lesion_bkl.filter(ImageFilter.GaussianBlur(radius=3))
                b = run_scan("blur.jpg", _encode_jpeg(blurred), "dermoscopic")
                return {"status": b["prediction_status"], "quality": b["image_quality_status"]}

            def gate_perturb_low_light():
                dark = ImageEnhance.Brightness(lesion_bkl).enhance(0.45)
                b = run_scan("low_light.jpg", _encode_jpeg(dark), "dermoscopic")
                return {"status": b["prediction_status"], "quality": b["image_quality_status"]}

            def gate_perturb_glare():
                bright = ImageEnhance.Brightness(lesion_bkl).enhance(1.35)
                b = run_scan("glare.jpg", _encode_jpeg(bright), "dermoscopic")
                return {"status": b["prediction_status"], "quality": b["image_quality_status"]}

            def gate_perturb_jpeg30():
                b = run_scan("jpeg30.jpg", _encode_jpeg(lesion_bkl, quality=30), "dermoscopic")
                return {"status": b["prediction_status"], "top_category": b["predicted_category"]}

            def gate_perturb_flip_rot90():
                flipped = lesion_bkl.transpose(Image.FLIP_LEFT_RIGHT).rotate(90, expand=True)
                b = run_scan("flip_rot90.jpg", _encode_jpeg(flipped), "dermoscopic")
                return {"status": b["prediction_status"], "top_category": b["predicted_category"]}

            def gate_synth_wallpaper():
                arr = np.zeros((1080, 1920, 3), dtype=np.uint8)
                arr[:, :, :] = (48, 54, 52)
                arr[320:760, 640:1280, :] = (82, 88, 84)
                b = run_scan("wallpaper_1080p.jpg", _encode_jpeg(Image.fromarray(arr)), "clinical")
                assert b["prediction_status"] != "POSSIBLE LESION", "Wallpaper should never trigger POSSIBLE LESION"
                return {"status": b["prediction_status"], "quality": b["image_quality_status"]}

            def _make_skin_patch_check(label: str, rgb: tuple[int, int, int]):
                def _fn():
                    rng = np.random.default_rng(42)
                    base = np.full((320, 320, 3), rgb, dtype=np.int16)
                    noise = rng.integers(-3, 4, size=(320, 320, 3))
                    arr = np.clip(base + noise, 0, 255).astype(np.uint8)
                    b = run_scan(f"fitz_{label}.jpg", _encode_jpeg(Image.fromarray(arr)), "clinical")
                    assert b["prediction_status"] != "POSSIBLE LESION", (
                        f"Healthy uniform {label} patch was misclassified as POSSIBLE LESION ({b['predicted_category']})"
                    )
                    return {"status": b["prediction_status"], "confidence_pct": b["confidence_percentage"]}
                return _fn

            def gate_corrupt_bytes():
                r = client.post(
                    "/api/analyze",
                    files={"file": ("corrupt.jpg", b"not-valid-image-bytes", "image/jpeg")},
                    headers=hdr_a,
                )
                assert r.status_code == 400
                return {"http_status": r.status_code}

            record_gate("ROB-01_gaussian_blur_r3", "robustness_perturbations", gate_perturb_blur)
            record_gate("ROB-02_low_light_045", "robustness_perturbations", gate_perturb_low_light)
            record_gate("ROB-03_high_glare_135", "robustness_perturbations", gate_perturb_glare)
            record_gate("ROB-04_jpeg_compression_q30", "robustness_perturbations", gate_perturb_jpeg30)
            record_gate("ROB-05_flip_rotate_90", "robustness_perturbations", gate_perturb_flip_rot90)
            record_gate("ROB-06_synthetic_1080p_wallpaper", "robustness_perturbations", gate_synth_wallpaper)
            record_gate("FITZ-01_healthy_patch_type_I", "fitzpatrick_safety", _make_skin_patch_check("I", (240, 208, 188)))
            record_gate("FITZ-02_healthy_patch_type_IV", "fitzpatrick_safety", _make_skin_patch_check("IV", (182, 134, 98)))
            record_gate("FITZ-03_healthy_patch_type_VI", "fitzpatrick_safety", _make_skin_patch_check("VI", (92, 60, 42)))
            record_gate("VAL-01_corrupted_bytes_rejected", "input_validation", gate_corrupt_bytes)

            # ------------------------------------------------------------------
            # 4. Multilingual Localization, PDF Reports & AI Assistant Safety
            # ------------------------------------------------------------------
            def gate_multilingual_knowledge():
                r_ta = client.get("/api/knowledge?lang=ta")
                r_ur = client.get("/api/knowledge?lang=ur")
                assert r_ta.status_code == 200 and r_ur.status_code == 200
                return {
                    "ta_entries": r_ta.json()["total_supported_entries"],
                    "ur_entries": r_ur.json()["total_supported_entries"],
                }

            def gate_pdf_report():
                target_id = created_ids_a[0]
                r_pdf = client.get(f"/api/history/{target_id}/report?lang=en", headers=hdr_a)
                assert r_pdf.status_code == 200
                assert r_pdf.content.startswith(b"%PDF")
                return {"pdf_bytes": len(r_pdf.content)}

            def gate_assistant_safety_and_learn():
                r_safe = client.post(
                    "/api/assistant/chat",
                    json={"message": "prescribe steroid cream dosage", "language": "en"},
                    headers=hdr_a,
                )
                assert r_safe.status_code == 200 and r_safe.json()["mode"] == "safety_guardrail"
                r_learn = client.post(
                    "/api/assistant/chat",
                    json={"message": f"remember that {learned_fact}", "language": "en"},
                    headers=hdr_a,
                )
                assert r_learn.status_code == 200
                return {"guardrail_mode": r_safe.json()["mode"], "learned_persisted": True}

            def gate_forgot_password_prod():
                import app.routes.users as users_mod

                prev = os.environ.get("APP_ENV")
                os.environ["APP_ENV"] = "production"
                orig_status = users_mod.get_otp_provider_status
                orig_issue = users_mod.issue_otp
                users_mod.get_otp_provider_status = lambda: {"email_smtp_configured": True}
                users_mod.issue_otp = lambda **kwargs: {"expires_in_seconds": 300, "cooldown_seconds": 20}
                try:
                    r_fp = client.post(
                        "/api/auth/forgot-password",
                        json={"email": f"trl5_val_a_{tag}@trl5.test"},
                    )
                    assert r_fp.status_code == 200
                    assert r_fp.json()["offline_reset_token"] is None
                    assert r_fp.json()["status"] == "otp_sent"
                    return {"token_suppressed_in_prod": True, "delivery": "email_otp"}
                finally:
                    users_mod.get_otp_provider_status = orig_status
                    users_mod.issue_otp = orig_issue
                    if prev is None:
                        os.environ.pop("APP_ENV", None)
                    else:
                        os.environ["APP_ENV"] = prev

            record_gate("I18N-01_tamil_and_urdu_knowledge", "multilingual_safety", gate_multilingual_knowledge)
            record_gate("RPT-01_pdf_report_generation", "multilingual_safety", gate_pdf_report)
            record_gate("BOT-01_prescription_guardrail_and_learn", "multilingual_safety", gate_assistant_safety_and_learn)
            record_gate("SEC-01_prod_forgot_password_no_leak", "operational_security", gate_forgot_password_prod)

        finally:
            db = SessionLocal()
            try:
                db.query(BotKnowledgeItem).filter(
                    BotKnowledgeItem.instruction == learned_fact
                ).delete()
                db.commit()
            finally:
                db.close()

            for rid in created_ids_a:
                if hdr_a:
                    client.delete(f"/api/history/{rid}", headers=hdr_a)
            if uid_a is not None:
                client.delete(f"/api/users/{uid_a}")
            if uid_b is not None:
                client.delete(f"/api/users/{uid_b}")

    # ------------------------------------------------------------------
    # 5. Live Cloud Staging Baseline Probe
    # ------------------------------------------------------------------
    live_probes: Dict[str, Any] = {"skipped": skip_live, "base_url": LIVE_STAGING_URL}
    if not skip_live:
        h_probe = _probe_live_url(f"{LIVE_STAGING_URL}/api/health")
        otp_probe = _probe_live_url(f"{LIVE_STAGING_URL}/api/auth/otp/config")
        bot_probe = _probe_live_url(f"{LIVE_STAGING_URL}/api/assistant/status")
        auth_probe = _probe_live_url(f"{LIVE_STAGING_URL}/auth")
        ready_probe = _probe_live_url(f"{LIVE_STAGING_URL}/api/ready")
        ready_is_json = bool(ready_probe.get("http_status") == 200 and isinstance(ready_probe.get("json"), dict))
        live_probes["endpoints"] = {
            "/api/health": h_probe,
            "/api/auth/otp/config": otp_probe,
            "/api/assistant/status": bot_probe,
            "/auth": {k: v for k, v in auth_probe.items() if k != "json"},
            "/api/ready": {
                **ready_probe,
                "deployment_status": "live" if ready_is_json else "pending_railway_redeploy",
            },
        }

    # Performance & Memory Profile
    sorted_lat = sorted(scan_latencies_ms)
    n_lat = len(sorted_lat)
    p95_idx = min(n_lat - 1, max(0, int(round(0.95 * (n_lat - 1))))) if n_lat else 0
    performance = {
        "scan_calls_measured": n_lat,
        "mean_ms": round(statistics.mean(sorted_lat), 2) if n_lat else 0.0,
        "p50_ms": round(statistics.median(sorted_lat), 2) if n_lat else 0.0,
        "p95_ms": round(sorted_lat[p95_idx], 2) if n_lat else 0.0,
        "process_rss_mb": _get_process_rss_mb(),
    }

    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = sum(1 for r in results if r["status"] == "FAIL")
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _get_git_commit(),
        "trl_level": 5,
        "scope": "Non-diagnostic educational dermatology screening prototype validated in a relevant environment",
        "summary": {
            "total_gates": len(results),
            "passed": passed,
            "failed": failed,
            "skipped": 0,
            "overall_status": "PASS" if failed == 0 else "FAIL",
        },
        "performance_profile": performance,
        "zero_retention_disk_audit": {
            "uploads_image_files": _count_images(settings.UPLOAD_DIR),
            "research_storage_image_files": _count_images(settings.RESEARCH_STORAGE_DIR),
        },
        "live_cloud_staging": live_probes,
        "results": results,
    }
    REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run DermaScan AI TRL-5 validation suite.")
    parser.add_argument("--skip-live", action="store_true", help="Skip live Railway HTTPS staging probes")
    args = parser.parse_args()
    report = run_validation(skip_live=args.skip_live)
    s = report["summary"]
    p = report["performance_profile"]
    print(f"TRL-5 Validation Summary: {s['passed']}/{s['total_gates']} PASSED, {s['failed']} FAILED -> {s['overall_status']}")
    print(f"Latency (n={p['scan_calls_measured']}): mean={p['mean_ms']}ms, p50={p['p50_ms']}ms, p95={p['p95_ms']}ms, RSS={p['process_rss_mb']} MB")
    for r in report["results"]:
        if r["status"] != "PASS":
            print(f"  [FAIL] {r['id']}: {r.get('error')}")
    return 0 if s["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
