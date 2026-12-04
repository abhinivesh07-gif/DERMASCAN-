"""
Approved Clinical Smartphone Dataset Downloader, Verifier & Deduplicator.

Downloads legally usable public datasets according to their licenses:
  1. SCIN (Google Research / Stanford Medicine — SCIN Data Use License)
     https://storage.googleapis.com/dx-scin-public-data/
  2. PAD-UFES-20 (UFES Brazil — CC BY 4.0, DOI: 10.17632/zr7vgbcyr2.1)
     https://data.mendeley.com/datasets/zr7vgbcyr2/1

Pipeline:
  - Downloads verified metadata CSVs and images.
  - Filters SCIN to high-consensus dermatologist labels (weight >= 0.45) mapped
    to clean canonical categories.
  - Verifies every image via PIL (removes corrupted/unreadable files).
  - Deduplicates exact (SHA-256) and near-duplicate (64-bit perceptual aHash)
    images to prevent leakage and dataset contamination.
  - Writes a unified, clean `data/clinical_combined/manifest.csv` with strict
    patient/case identifiers (`group_id`) for zero-leakage splitting.
"""

from __future__ import annotations

import ast
import concurrent.futures
import csv
import hashlib
import json
import sys
import time
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.clinical_categories import (
    CLINICAL_CLASSES,
    PAD_UFES_LABEL_MAP,
    SCIN_LABEL_MAP,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / "data"
SCIN_DIR = DATA_ROOT / "scin"
SCIN_IMG_DIR = SCIN_DIR / "images"
PAD_DIR = DATA_ROOT / "pad_ufes_20"
PAD_IMG_DIR = PAD_DIR / "images"
COMBINED_DIR = DATA_ROOT / "clinical_combined"

SCIN_BASE_URL = "https://storage.googleapis.com/dx-scin-public-data/"
PAD_MENDELEY_API = "https://data.mendeley.com/api/datasets/zr7vgbcyr2/files?version=1"


def _download_url(url: str, dest: Path, label: str = "") -> None:
    if dest.exists() and dest.stat().st_size > 1000:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "DermaScan-AI/1.0"})
    tmp = dest.with_suffix(dest.suffix + ".part")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length", 0))
        done = 0
        last_log = 0
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if label and total > 50_000_000 and (done - last_log) >= 200 * 1024 * 1024:
                print(f"  {label}: {done/1e6:.1f} / {total/1e6:.1f} MB ({100*done/total:.1f}%)", flush=True)
                last_log = done
    tmp.replace(dest)
    if label:
        print(f"[OK] {label} ({dest.stat().st_size/1e6:.1f} MB in {time.time()-t0:.1f}s)", flush=True)


def download_pad_ufes_20() -> List[Dict]:
    """Download PAD-UFES-20 (CC BY 4.0) from Mendeley Data and extract PNG images."""
    PAD_DIR.mkdir(parents=True, exist_ok=True)
    PAD_IMG_DIR.mkdir(parents=True, exist_ok=True)

    meta_path = PAD_DIR / "metadata.csv"
    existing_imgs = list(PAD_IMG_DIR.rglob("*.png"))
    if not (meta_path.exists() and len(existing_imgs) >= 2200):
        print("[PAD-UFES-20] Querying Mendeley Data API (CC BY 4.0)...", flush=True)
        req = urllib.request.Request(PAD_MENDELEY_API, headers={"User-Agent": "DermaScan-AI/1.0"})
        files = json.loads(urllib.request.urlopen(req, timeout=30).read())

        for f in files:
            fname = f["filename"]
            dl_url = f.get("content_details", {}).get("download_url")
            if not dl_url:
                continue
            dest = PAD_DIR / fname
            if fname.endswith(".csv"):
                _download_url(dl_url, dest, label=f"PAD-UFES-20/{fname}")
            elif fname.endswith(".zip"):
                _download_url(dl_url, dest, label=f"PAD-UFES-20/{fname}")
                print(f"[EXTRACT] {fname} -> {PAD_IMG_DIR}", flush=True)
                with zipfile.ZipFile(dest, "r") as zf:
                    for member in zf.namelist():
                        if member.lower().endswith((".png", ".jpg", ".jpeg")) and not member.startswith("__MACOSX"):
                            out_name = Path(member).name
                            out_file = PAD_IMG_DIR / out_name
                            if not out_file.exists():
                                with zf.open(member) as src, open(out_file, "wb") as dst:
                                    dst.write(src.read())
                dest.unlink(missing_ok=True)
                print(f"[CLEANUP] Removed zip {fname}", flush=True)
    else:
        print(f"[SKIP] PAD-UFES-20 already extracted ({len(existing_imgs)} images).", flush=True)

    # Index extracted image paths by filename
    img_lookup = {p.name: p for p in PAD_IMG_DIR.rglob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg"}}
    rows = []
    with open(meta_path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            diag = (r.get("diagnostic") or "").strip().upper()
            mapped = PAD_UFES_LABEL_MAP.get(diag)
            img_id = (r.get("img_id") or "").strip()
            if not mapped or img_id not in img_lookup:
                continue
            patient_id = (r.get("patient_id") or r.get("lesion_id") or img_id).strip()
            rows.append({
                "source": "pad_ufes_20",
                "group_id": f"pad_{patient_id}",
                "raw_label": diag,
                "label": mapped,
                "image_path": str(img_lookup[img_id]),
                "biopsy_confirmed": str(r.get("biopsed", "")).strip().lower() == "true",
            })

    print(f"[PAD-UFES-20] Indexed {len(rows)} labeled smartphone images.", flush=True)
    return rows


def download_scin_subset(min_consensus_weight: float = 0.45) -> List[Dict]:
    """Download high-consensus SCIN smartphone images for approved clinical categories."""
    SCIN_DIR.mkdir(parents=True, exist_ok=True)
    SCIN_IMG_DIR.mkdir(parents=True, exist_ok=True)

    for fname in ["scin_cases.csv", "scin_labels.csv"]:
        _download_url(f"{SCIN_BASE_URL}dataset/{fname}", SCIN_DIR / fname, label=f"SCIN/{fname}")

    cases = {r["case_id"]: r for r in csv.DictReader(open(SCIN_DIR / "scin_cases.csv", encoding="utf-8"))}
    labels = list(csv.DictReader(open(SCIN_DIR / "scin_labels.csv", encoding="utf-8")))

    tasks: List[Tuple[str, Path, Dict]] = []
    for row in labels:
        raw = (row.get("weighted_skin_condition_label") or "").strip()
        if not raw or raw == "{}":
            continue
        try:
            label_weights = ast.literal_eval(raw)
        except Exception:
            continue
        if not label_weights:
            continue
        best_lbl, best_w = max(label_weights.items(), key=lambda kv: kv[1])
        mapped = SCIN_LABEL_MAP.get(best_lbl)
        if not mapped or float(best_w) < min_consensus_weight:
            continue

        case_id = row["case_id"]
        c = cases.get(case_id, {})
        for slot in ["image_1_path", "image_2_path", "image_3_path"]:
            rel = (c.get(slot) or "").strip()
            if not rel:
                continue
            local_name = f"scin_{case_id}_{Path(rel).name}"
            local_path = SCIN_IMG_DIR / local_name
            url = f"{SCIN_BASE_URL}{rel.lstrip('/')}"
            tasks.append((
                url,
                local_path,
                {
                    "source": "scin",
                    "group_id": f"scin_{case_id}",
                    "raw_label": best_lbl,
                    "label": mapped,
                    "image_path": str(local_path),
                    "biopsy_confirmed": False,
                },
            ))

    print(f"[SCIN] Preparing {len(tasks)} consensus smartphone images (weight >= {min_consensus_weight})...", flush=True)

    def _fetch_one(item: Tuple[str, Path, Dict]) -> Optional[Dict]:
        url, dest, meta = item
        try:
            if not (dest.exists() and dest.stat().st_size > 1000):
                req = urllib.request.Request(url, headers={"User-Agent": "DermaScan-AI/1.0"})
                tmp = dest.with_suffix(dest.suffix + ".part")
                with urllib.request.urlopen(req, timeout=30) as resp, open(tmp, "wb") as out:
                    out.write(resp.read())
                tmp.replace(dest)
            return meta
        except Exception:
            return None

    t0 = time.time()
    rows: List[Dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=14) as ex:
        for i, res in enumerate(ex.map(_fetch_one, tasks), start=1):
            if res is not None:
                rows.append(res)
            if i % 500 == 0 or i == len(tasks):
                print(f"  [SCIN] Processed {i}/{len(tasks)} images ({len(rows)} ready, {time.time()-t0:.1f}s)", flush=True)

    return rows


def _compute_image_hashes(path: Path) -> Optional[Tuple[str, str]]:
    """Verify image readability via PIL and return (sha256, 64-bit perceptual aHash)."""
    try:
        raw_bytes = path.read_bytes()
        sha = hashlib.sha256(raw_bytes).hexdigest()
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            if min(w, h) < 48:
                return None
            small = rgb.convert("L").resize((8, 8), Image.Resampling.BILINEAR)
            arr = np.asarray(small, dtype=np.float32)
            bits = (arr >= arr.mean()).flatten()
            ahash = "".join("1" if b else "0" for b in bits)
        return sha, ahash
    except Exception:
        return None


def verify_and_deduplicate(rows: List[Dict]) -> pd.DataFrame:
    """Remove corrupted images, exact SHA-256 duplicates, and near-duplicate aHash collisions."""
    print(f"\n[CLEAN] Verifying & deduplicating {len(rows)} candidate clinical images...", flush=True)
    seen_sha = set()
    seen_ahash = set()
    clean_rows = []
    corrupted = 0
    exact_dups = 0
    near_dups = 0

    for r in rows:
        p = Path(r["image_path"])
        hashes = _compute_image_hashes(p)
        if hashes is None:
            corrupted += 1
            continue
        sha, ahash = hashes
        if sha in seen_sha:
            exact_dups += 1
            continue
        if ahash in seen_ahash:
            near_dups += 1
            continue
        seen_sha.add(sha)
        seen_ahash.add(ahash)
        r_copy = dict(r)
        r_copy["sha256"] = sha
        r_copy["ahash"] = ahash
        clean_rows.append(r_copy)

    df = pd.DataFrame(clean_rows)
    df = df[df["label"].isin(CLINICAL_CLASSES)].reset_index(drop=True)

    COMBINED_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = COMBINED_DIR / "manifest.csv"
    df.to_csv(manifest_path, index=False)

    stats = {
        "total_candidates": len(rows),
        "corrupted_or_too_small_removed": corrupted,
        "exact_sha256_duplicates_removed": exact_dups,
        "near_ahash_duplicates_removed": near_dups,
        "clean_images_retained": int(len(df)),
        "unique_patient_case_groups": int(df["group_id"].nunique()),
        "class_distribution": dict(Counter(df["label"]).most_common()),
        "source_distribution": dict(Counter(df["source"])),
    }
    (COMBINED_DIR / "cleaning_report.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")

    print("\n=== CLINICAL DATASET CLEANING & INSPECTION REPORT ===", flush=True)
    print(f"Candidates inspected : {stats['total_candidates']}", flush=True)
    print(f"Corrupted removed    : {corrupted}", flush=True)
    print(f"Exact dups removed   : {exact_dups}", flush=True)
    print(f"Near dups removed    : {near_dups}", flush=True)
    print(f"Clean images retained: {stats['clean_images_retained']} across {stats['unique_patient_case_groups']} unique patient/case groups", flush=True)
    print("Class distribution:", flush=True)
    for cls, cnt in Counter(df["label"]).most_common():
        groups = df[df["label"] == cls]["group_id"].nunique()
        print(f"  {cls:22s}: {cnt:4d} images ({groups:3d} unique patients/cases)", flush=True)
    print(f"Saved clean manifest to {manifest_path}", flush=True)
    return df


def main() -> None:
    pad_rows = download_pad_ufes_20()
    scin_rows = download_scin_subset(min_consensus_weight=0.45)
    verify_and_deduplicate(pad_rows + scin_rows)


if __name__ == "__main__":
    main()
