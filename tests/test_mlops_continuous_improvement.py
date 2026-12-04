"""
End-to-end automated tests for DermaScan AI Continuous Model Improvement (MLOps):
1. Default upload (no consent) never stores a research copy.
2. Explicit opt-in consent strips EXIF metadata & stores anonymized PNG in isolated storage.
3. AI prediction is NEVER treated as ground truth; verification before expert annotation is rejected.
4. Two-stage Expert Annotation -> Independent Verification moves image to approved/ storage.
5. Consent revocation permanently deletes the anonymized image file.
6. Immutable Dataset Versioning snapshots ONLY verified + active-consent samples.
7. Controlled Offline Retraining trains a candidate checkpoint while production stays active.
8. Atomic Promotion hot-reloads candidate; One-Click Rollback restores original production model.
"""

from __future__ import annotations

import io
import shutil
import sys
from pathlib import Path

import pandas as pd
from PIL import Image
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.db import SessionLocal
from app.main import app
from app.models.tables import DatasetVersion, ModelVersion, ResearchContribution

MODEL_DIR = BACKEND_DIR / "saved_model"
DATA_DIR = PROJECT_ROOT / "data" / "ham10000"


def _sample_jpeg_with_exif() -> bytes:
    img_path = PROJECT_ROOT / "tests" / "fixtures" / "sample_lesion_bkl.jpg"
    if (MODEL_DIR / "splits.csv").exists():
        splits_df = pd.read_csv(MODEL_DIR / "splits.csv")
        row = splits_df[splits_df["split"] == "test"].iloc[0]
        cand = DATA_DIR / "images" / f"{row['image_id']}.jpg"
        if cand.exists():
            img_path = cand
    img = Image.open(img_path).convert("RGB")
    exif = Image.Exif()
    exif[0x010F] = "PrivatePhoneCamera"  # Make
    exif[0x013B] = "Patient John Doe"    # Artist (PII)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def test_full_continuous_improvement_consent_annotation_retrain_promote_and_rollback():
    jpeg_with_pii = _sample_jpeg_with_exif()
    created_analysis_ids = []
    created_contrib_ids = []
    created_ds_id = None
    created_model_id = None
    created_model_dir = None
    created_ds_dir = None

    try:
        with TestClient(app) as client:
            # 1. Upload WITHOUT explicit consent -> must NOT create research contribution
            r_no_consent = client.post(
                "/api/analyze?mode=dermoscopic&research_consent=false",
                files={"file": ("no_consent.jpg", jpeg_with_pii, "image/jpeg")},
            )
            assert r_no_consent.status_code == 200
            d0 = r_no_consent.json()
            created_analysis_ids.append(d0["id"])
            assert d0["research_contribution_id"] is None

            # 2. Upload WITH explicit opt-in consent -> anonymized copy saved in isolated pending storage
            r_yes = client.post(
                "/api/analyze?mode=dermoscopic&research_consent=true",
                files={"file": ("patient_john_doe.jpg", jpeg_with_pii, "image/jpeg")},
            )
            assert r_yes.status_code == 200
            d1 = r_yes.json()
            created_analysis_ids.append(d1["id"])
            cid = d1["research_contribution_id"]
            assert cid is not None
            created_contrib_ids.append(cid)

            # Verify EXIF/PII stripped and expert_label is strictly None
            db = SessionLocal()
            try:
                c_row = db.query(ResearchContribution).filter(ResearchContribution.id == cid).first()
                assert c_row is not None
                assert c_row.status == "pending_annotation"
                assert c_row.expert_label is None  # AI prediction NEVER assumed as ground truth
                assert "research_storage" in c_row.anon_image_path
                assert "patient_john_doe" not in c_row.anon_image_path
                with Image.open(c_row.anon_image_path) as anon_im:
                    assert len(anon_im.getexif()) == 0, "EXIF metadata was not stripped!"
            finally:
                db.close()

            # 3. Attempting to verify BEFORE expert annotation MUST fail (400)
            r_premature = client.post(
                f"/api/mlops/contributions/{cid}/verify",
                json={"approved": True, "verifier_name": "Dr. Verifier"},
            )
            assert r_premature.status_code == 400

            # 4. Stage 1 Expert Annotation -> Stage 2 Independent Verification
            r_ann = client.post(
                f"/api/mlops/contributions/{cid}/annotate",
                json={
                    "expert_label": "nv",
                    "annotator_name": "Dr. Dermatologist",
                    "notes": "Confirmed melanocytic nevus on dermoscopy.",
                },
            )
            assert r_ann.status_code == 200
            assert r_ann.json()["status"] == "annotated"
            assert r_ann.json()["expert_label"] == "nv"

            r_ver = client.post(
                f"/api/mlops/contributions/{cid}/verify",
                json={
                    "approved": True,
                    "verifier_name": "Dr. Senior Reviewer",
                    "notes": "Independent verification approved.",
                },
            )
            assert r_ver.status_code == 200
            assert r_ver.json()["status"] == "verified"
            assert "/approved/" in r_ver.json()["anon_image_url"]

            # 5. Test consent revocation on a second contribution permanently deletes its file
            r_yes2 = client.post(
                "/api/analyze?mode=dermoscopic&research_consent=true",
                files={"file": ("revoke_me.jpg", jpeg_with_pii, "image/jpeg")},
            )
            d2 = r_yes2.json()
            created_analysis_ids.append(d2["id"])
            cid2 = d2["research_contribution_id"]
            created_contrib_ids.append(cid2)

            db = SessionLocal()
            c2_path = Path(db.query(ResearchContribution).filter(ResearchContribution.id == cid2).first().anon_image_path)
            db.close()
            assert c2_path.exists()

            r_rev = client.post(f"/api/mlops/contributions/{cid2}/revoke-consent")
            assert r_rev.status_code == 200
            assert r_rev.json()["status"] == "revoked"
            assert not c2_path.exists(), "Revoked research image was not deleted from disk!"

            # 6. Create Immutable Dataset Version (includes verified cid, excludes revoked cid2)
            r_ds = client.post(
                "/api/mlops/datasets/create",
                json={"mode": "dermoscopic", "notes": "Pytest snapshot", "created_by": "pytest"},
            )
            assert r_ds.status_code == 201, r_ds.text
            ds = r_ds.json()
            created_ds_id = ds["id"]
            created_ds_dir = Path(ds["manifest_path"]).parent
            assert ds["added_verified_count"] >= 1
            assert Path(ds["manifest_path"]).exists()

            # Record current baseline active model version before retraining
            models_before = client.get("/api/mlops/models?mode=dermoscopic").json()["items"]
            baseline = next(m for m in models_before if m["is_active"])

            # 7. Controlled Retraining (1 epoch offline synchronous for test determinism)
            r_ret = client.post(
                "/api/mlops/retrain",
                json={
                    "mode": "dermoscopic",
                    "dataset_version_id": created_ds_id,
                    "epochs": 1,
                    "notes": "Pytest candidate retrain",
                    "synchronous": True,
                },
            )
            assert r_ret.status_code == 202, r_ret.text
            cand = r_ret.json()
            created_model_id = cand["id"]
            assert cand["status"] == "candidate"
            assert cand["is_active"] is False  # Never auto-promoted; production stayed live!
            assert cand["accuracy"] is not None and 0.0 <= cand["accuracy"] <= 1.0
            assert cand["macro_sensitivity"] is not None and cand["macro_specificity"] is not None

            # Verify production model remained the original baseline throughout training
            assert client.get("/api/health").json()["model_version"] == baseline["version_tag"]

            # 8. Promote candidate -> verify hot-reload -> Rollback to baseline!
            r_prom = client.post(f"/api/mlops/models/{created_model_id}/promote")
            assert r_prom.status_code == 200
            assert r_prom.json()["is_active"] is True
            assert client.get("/api/health").json()["model_version"] == cand["version_tag"]

            r_rb = client.post(
                "/api/mlops/models/rollback",
                json={"mode": "dermoscopic", "target_version_id": baseline["id"]},
            )
            assert r_rb.status_code == 200
            assert r_rb.json()["version_tag"] == baseline["version_tag"]
            assert client.get("/api/health").json()["model_version"] == baseline["version_tag"]

            # Clean up test records via API
            for aid in created_analysis_ids:
                client.delete(f"/api/history/{aid}")

    finally:
        # Clean up test DB artifacts & temp registry files so local DB stays tidy
        db = SessionLocal()
        try:
            if created_model_id:
                mv = db.query(ModelVersion).filter(ModelVersion.id == created_model_id).first()
                if mv:
                    created_model_dir = Path(mv.checkpoint_path).parent
                    db.delete(mv)
            if created_ds_id:
                dv = db.query(DatasetVersion).filter(DatasetVersion.id == created_ds_id).first()
                if dv:
                    db.delete(dv)
            for cid in created_contrib_ids:
                c = db.query(ResearchContribution).filter(ResearchContribution.id == cid).first()
                if c:
                    if c.anon_image_path:
                        Path(c.anon_image_path).unlink(missing_ok=True)
                    db.delete(c)
            db.commit()
        finally:
            db.close()
        if created_model_dir and created_model_dir.exists() and "registry" in str(created_model_dir):
            shutil.rmtree(created_model_dir, ignore_errors=True)
        if created_ds_dir and created_ds_dir.exists() and "datasets" in str(created_ds_dir):
            shutil.rmtree(created_ds_dir, ignore_errors=True)
