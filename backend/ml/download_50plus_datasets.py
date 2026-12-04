"""
50+ Skin Condition Multi-Source Dermatology Dataset Builder for DermaScan AI (v2.0).

Combines four peer-reviewed / properly licensed clinical dermatology datasets with
strict image verification, near-duplicate clique grouping, SHA-256 + perceptual aHash
deduplication, and Fitzpatrick skin-tone metadata tracking:
  1. Fitzpatrick17k (`Layered-Labs/Fitzpatrick17k`, CC BY-NC-SA 3.0) filtered &
     clique-grouped with CleanPatrick (`Digital-Dermatology/CleanPatrick`, CC BY-NC 4.0).
  2. SCIN (`dx-scin-public-data`, Google Research / Stanford, SCIN Data Use License)
     grouped strictly by `case_id`.
  3. PAD-UFES-20 (`data/pad_ufes_20`, UFES Brazil, CC BY 4.0) grouped strictly by `patient_id`.
  4. DermNet targeted subset (`Muzmmillcoste/dermnet`, MIT) ONLY for conditions absent
     or sparse in the above sources (Atopic Dermatitis, Alopecia Areata, Nail Fungus,
     Melasma/Pigmentation, Autoimmune Bullous, and Tinea/Athlete's Foot), capped per
     class so it supplements without dominating Fitzpatrick17k/SCIN.

Outputs:
  - `data/clinical_50plus/manifest.csv`
  - `data/clinical_50plus/dataset_summary.json`
"""

from __future__ import annotations

import ast
import concurrent.futures
import csv
import hashlib
import io
import json
import sys
import time
import urllib.request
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
    DERMNET_LABEL_MAP,
    FITZPATRICK17K_LABEL_MAP,
    PAD_UFES_LABEL_MAP,
    SCIN_LABEL_MAP,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / "data"

FITZ_DIR = DATA_ROOT / "fitzpatrick17k"
FITZ_IMG_DIR = FITZ_DIR / "images"
DERMNET_DIR = DATA_ROOT / "dermnet_selected"
DERMNET_IMG_DIR = DERMNET_DIR / "images"
SCIN_DIR = DATA_ROOT / "scin"
SCIN_IMG_DIR = SCIN_DIR / "images"
PAD_DIR = DATA_ROOT / "pad_ufes_20"
PAD_IMG_DIR = PAD_DIR / "images"
OUT_DIR = DATA_ROOT / "clinical_50plus"

CLEANPATRICK_CSV_URL = (
    "https://huggingface.co/datasets/Digital-Dermatology/CleanPatrick/resolve/main/combined_annotations.csv"
)
FITZ_PARQUET_URLS = [
    f"https://huggingface.co/datasets/Layered-Labs/Fitzpatrick17k/resolve/main/data/train-0000{i}-of-00003.parquet"
    for i in range(3)
]
DERMNET_PARQUET_URLS = [
    "https://huggingface.co/datasets/Muzmmillcoste/dermnet/resolve/main/data/test-00000-of-00001.parquet",
    "https://huggingface.co/datasets/Muzmmillcoste/dermnet/resolve/main/data/train-00000-of-00003.parquet",
    "https://huggingface.co/datasets/Muzmmillcoste/dermnet/resolve/main/data/train-00001-of-00003.parquet",
    "https://huggingface.co/datasets/Muzmmillcoste/dermnet/resolve/main/data/train-00002-of-00003.parquet",
]
SCIN_BASE_URL = "https://storage.googleapis.com/dx-scin-public-data/"

DERMNET_CLASS_NAMES = [
    "Acne and Rosacea Photos",
    "Actinic Keratosis Basal Cell Carcinoma and other Malignant Lesions",
    "Atopic Dermatitis Photos",
    "Bullous Disease Photos",
    "Cellulitis Impetigo and other Bacterial Infections",
    "Eczema Photos",
    "Exanthems and Drug Eruptions",
    "Hair Loss Photos Alopecia and other Hair Diseases",
    "Herpes HPV and other STDs Photos",
    "Light Diseases and Disorders of Pigmentation",
    "Lupus and other Connective Tissue diseases",
    "Melanoma Skin Cancer Nevi and Moles",
    "Nail Fungus and other Nail Disease",
    "Poison Ivy Photos and other Contact Dermatitis",
    "Psoriasis pictures Lichen Planus and related diseases",
    "Scabies Lyme Disease and other Infestations and Bites",
    "Seborrheic Keratoses and other Benign Tumors",
    "Systemic Disease",
    "Tinea Ringworm Candidiasis and other Fungal Infections",
    "Urticaria Hives",
    "Vascular Tumors",
    "Vasculitis Photos",
    "Warts Molluscum and other Viral Infections",
]

# Cap DermNet targeted classes so no single DermNet bucket dominates Fitzpatrick17k/SCIN
MAX_DERMNET_PER_CLASS = 360


def _download_file(url: str, dest: Path, label: str = "") -> None:
    if dest.exists() and dest.stat().st_size > 1024:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "DermaScan-AI/2.0"})
    tmp = dest.with_suffix(dest.suffix + ".part")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=240) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length", 0))
        done = 0
        last_log = 0
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if label and total > 40_000_000 and (done - last_log) >= 150 * 1024 * 1024:
                print(
                    f"  {label}: {done/1e6:.1f}/{total/1e6:.1f} MB ({100*done/total:.1f}%)",
                    flush=True,
                )
                last_log = done
    tmp.replace(dest)
    if label:
        print(f"[OK] {label} ({dest.stat().st_size/1e6:.1f} MB in {time.time()-t0:.1f}s)", flush=True)


def _compute_hashes(img: Image.Image, raw_bytes: Optional[bytes] = None) -> Tuple[str, str]:
    if raw_bytes is None:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        raw_bytes = buf.getvalue()
    sha = hashlib.sha256(raw_bytes).hexdigest()[:24]
    gray = np.asarray(img.convert("L").resize((8, 8), Image.Resampling.BILINEAR), dtype=np.float32)
    bits = (gray >= gray.mean()).flatten()
    ahash = "".join(f"{int(''.join('1' if b else '0' for b in bits[i:i+4]), 2):x}" for i in range(0, 64, 4))
    return sha, ahash


def _extract_pil(img_cell) -> Optional[Image.Image]:
    if img_cell is None:
        return None
    if isinstance(img_cell, dict):
        b = img_cell.get("bytes")
        if b:
            return Image.open(io.BytesIO(b)).convert("RGB")
        p = img_cell.get("path")
        if p and Path(p).exists():
            return Image.open(p).convert("RGB")
    elif isinstance(img_cell, (bytes, bytearray)):
        return Image.open(io.BytesIO(img_cell)).convert("RGB")
    elif isinstance(img_cell, Image.Image):
        return img_cell.convert("RGB")
    return None


def _parse_fitz_scin(raw_val: str) -> int:
    s = str(raw_val or "").upper()
    for roman, num in [("FST6", 6), ("FST5", 5), ("FST4", 4), ("FST3", 3), ("FST2", 2), ("FST1", 1)]:
        if roman in s:
            return num
    return -1


def build_fitzpatrick17k_rows() -> List[Dict]:
    """Download CleanPatrick + Fitzpatrick17k parquets, filter off-topic samples, and extract clean images."""
    FITZ_DIR.mkdir(parents=True, exist_ok=True)
    FITZ_IMG_DIR.mkdir(parents=True, exist_ok=True)

    cp_path = FITZ_DIR / "cleanpatrick_annotations.csv"
    _download_file(CLEANPATRICK_CSV_URL, cp_path, label="CleanPatrick/combined_annotations.csv")
    cp_df = pd.read_csv(cp_path)
    cp_lookup = {
        str(r["md5hash"]).strip(): {
            "nd_clique": int(r["nd_clique"]) if pd.notna(r["nd_clique"]) else -1,
            "off_topic": int(r["off_topic_sample"]) if pd.notna(r["off_topic_sample"]) else 0,
            "label_error": int(r["label_error"]) if pd.notna(r["label_error"]) else 0,
            "fitz": int(r["fitzpatrick"]) if pd.notna(r["fitzpatrick"]) else -1,
        }
        for _, r in cp_df.iterrows()
    }

    rows: List[Dict] = []
    skipped_offtopic = 0
    skipped_unmapped = 0

    for idx, url in enumerate(FITZ_PARQUET_URLS):
        pq_path = FITZ_DIR / f"train-0000{idx}-of-00003.parquet"
        _download_file(url, pq_path, label=f"Fitzpatrick17k/part-{idx+1}/3")
        df = pd.read_parquet(pq_path, columns=["image", "md5hash", "label", "fitzpatrick_scale"])
        for _, r in df.iterrows():
            raw_lbl = str(r["label"] or "").strip().lower()
            mapped = FITZPATRICK17K_LABEL_MAP.get(raw_lbl)
            if not mapped:
                skipped_unmapped += 1
                continue

            md5 = str(r["md5hash"] or "").strip()
            cp = cp_lookup.get(md5, {})
            if cp.get("off_topic", 0) == 1:
                skipped_offtopic += 1
                continue

            # Group by CleanPatrick near-duplicate clique ID so near-duplicates NEVER cross splits
            clique = cp.get("nd_clique", -1)
            group_id = f"fitz_clq_{clique}" if clique >= 0 else f"fitz_md5_{md5}"

            fitz_val = int(r["fitzpatrick_scale"]) if pd.notna(r["fitzpatrick_scale"]) else cp.get("fitz", -1)
            if fitz_val not in {1, 2, 3, 4, 5, 6}:
                fitz_val = -1

            out_path = FITZ_IMG_DIR / f"{md5}.jpg"
            if not out_path.exists() or out_path.stat().st_size < 500:
                try:
                    im = _extract_pil(r["image"])
                    if im is None or min(im.size) < 48:
                        continue
                    # Cap extreme sizes to keep disk & DataLoader fast while preserving full clinical detail
                    if max(im.size) > 768:
                        im.thumbnail((768, 768), Image.Resampling.LANCZOS)
                    im.save(out_path, format="JPEG", quality=92)
                except Exception:
                    continue

            rows.append({
                "source": "fitzpatrick17k",
                "group_id": group_id,
                "raw_label": raw_lbl,
                "label": mapped,
                "fitzpatrick_scale": fitz_val,
                "cleanpatrick_label_error": int(cp.get("label_error", 0)),
                "image_path": str(out_path),
            })

        # Free parquet disk space once images are cleanly extracted
        del df

    print(
        f"[Fitzpatrick17k] Extracted {len(rows)} clean images "
        f"(filtered {skipped_offtopic} off-topic, {skipped_unmapped} unmapped).",
        flush=True,
    )
    return rows


def build_scin_rows(min_consensus_weight: float = 0.35) -> List[Dict]:
    """Download & index SCIN smartphone images for all 60+ mapped clinical categories."""
    SCIN_DIR.mkdir(parents=True, exist_ok=True)
    SCIN_IMG_DIR.mkdir(parents=True, exist_ok=True)

    for fname in ["scin_cases.csv", "scin_labels.csv"]:
        _download_file(f"{SCIN_BASE_URL}dataset/{fname}", SCIN_DIR / fname, label=f"SCIN/{fname}")

    cases = {r["case_id"]: r for r in csv.DictReader(open(SCIN_DIR / "scin_cases.csv", encoding="utf-8"))}
    labels = list(csv.DictReader(open(SCIN_DIR / "scin_labels.csv", encoding="utf-8")))

    tasks: List[Tuple[str, Path, Dict]] = []
    for row in labels:
        raw = (row.get("weighted_skin_condition_label") or "").strip()
        if not raw or raw == "{}":
            continue
        try:
            weighted: Dict[str, float] = ast.literal_eval(raw)
        except Exception:
            continue
        if not weighted:
            continue

        # Sort by highest dermatologist consensus weight and pick top mapped condition >= threshold
        ranked = sorted(weighted.items(), key=lambda kv: float(kv[1]), reverse=True)
        top_cond, top_weight = ranked[0][0], float(ranked[0][1])
        mapped = SCIN_LABEL_MAP.get(top_cond)
        if not mapped or top_weight < min_consensus_weight:
            continue

        cid = row["case_id"]
        case = cases.get(cid)
        if not case:
            continue

        fitz_val = _parse_fitz_scin(case.get("fitzpatrick_skin_type", ""))
        for col in ("image_1_path", "image_2_path", "image_3_path"):
            rel_path = (case.get(col) or "").strip()
            if not rel_path:
                continue
            fname = Path(rel_path).name
            dest = SCIN_IMG_DIR / fname
            tasks.append((
                f"{SCIN_BASE_URL}{rel_path}",
                dest,
                {
                    "source": "scin",
                    "group_id": f"scin_{cid}",
                    "raw_label": top_cond,
                    "label": mapped,
                    "fitzpatrick_scale": fitz_val,
                    "cleanpatrick_label_error": 0,
                    "image_path": str(dest),
                },
            ))

    missing = [(u, d) for u, d, _ in tasks if not (d.exists() and d.stat().st_size > 1000)]
    print(f"[SCIN] Matched {len(tasks)} images across mapped conditions ({len(missing)} new to download).", flush=True)

    if missing:
        t0 = time.time()
        ok = 0

        def _fetch(item: Tuple[str, Path]) -> bool:
            u, d = item
            try:
                _download_file(u, d)
                return True
            except Exception:
                return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            for res in pool.map(_fetch, missing):
                if res:
                    ok += 1
        print(f"[SCIN] Downloaded {ok}/{len(missing)} new images in {time.time()-t0:.1f}s.", flush=True)

    rows = [meta for _, dest, meta in tasks if dest.exists() and dest.stat().st_size > 1000]
    print(f"[SCIN] Ready: {len(rows)} verified smartphone images.", flush=True)
    return rows


def build_pad_ufes_rows() -> List[Dict]:
    """Index already-downloaded PAD-UFES-20 (CC BY 4.0) images with patient grouping & Fitzpatrick tone."""
    meta_path = PAD_DIR / "metadata.csv"
    if not meta_path.exists():
        print("[PAD-UFES-20] metadata.csv missing; skipping.", flush=True)
        return []
    img_lookup = {p.name: p for p in PAD_IMG_DIR.rglob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg"}}
    rows: List[Dict] = []
    with open(meta_path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            diag = (r.get("diagnostic") or "").strip().upper()
            mapped = PAD_UFES_LABEL_MAP.get(diag)
            img_id = (r.get("img_id") or "").strip()
            if not mapped or img_id not in img_lookup:
                continue
            patient_id = (r.get("patient_id") or r.get("lesion_id") or img_id).strip()
            try:
                fitz_val = int(float(r.get("fitspatrick") or -1))
                if fitz_val not in {1, 2, 3, 4, 5, 6}:
                    fitz_val = -1
            except Exception:
                fitz_val = -1
            rows.append({
                "source": "pad_ufes_20",
                "group_id": f"pad_{patient_id}",
                "raw_label": diag,
                "label": mapped,
                "fitzpatrick_scale": fitz_val,
                "cleanpatrick_label_error": 0,
                "image_path": str(img_lookup[img_id]),
            })
    print(f"[PAD-UFES-20] Ready: {len(rows)} biopsy/clinical smartphone images.", flush=True)
    return rows


def build_dermnet_targeted_rows() -> List[Dict]:
    """Extract ONLY targeted DermNet categories absent/sparse in Fitzpatrick17k + SCIN."""
    DERMNET_DIR.mkdir(parents=True, exist_ok=True)
    DERMNET_IMG_DIR.mkdir(parents=True, exist_ok=True)

    idx_to_mapped: Dict[int, Tuple[str, str]] = {}
    for i, name in enumerate(DERMNET_CLASS_NAMES):
        if name in DERMNET_LABEL_MAP:
            idx_to_mapped[i] = (name, DERMNET_LABEL_MAP[name])

    counts = Counter()
    rows: List[Dict] = []

    for p_idx, url in enumerate(DERMNET_PARQUET_URLS):
        if all(counts[m] >= MAX_DERMNET_PER_CLASS for _, m in idx_to_mapped.values()):
            break
        fname = Path(url).name
        pq_path = DERMNET_DIR / fname
        _download_file(url, pq_path, label=f"DermNet/{fname}")
        df = pd.read_parquet(pq_path)
        for r_idx, r in df.iterrows():
            lbl_idx = int(r["label"])
            if lbl_idx not in idx_to_mapped:
                continue
            raw_name, mapped = idx_to_mapped[lbl_idx]
            if counts[mapped] >= MAX_DERMNET_PER_CLASS:
                continue

            out_path = DERMNET_IMG_DIR / f"dn_{p_idx}_{r_idx}_{mapped}.jpg"
            try:
                if not out_path.exists() or out_path.stat().st_size < 500:
                    im = _extract_pil(r["image"])
                    if im is None or min(im.size) < 48:
                        continue
                    if max(im.size) > 768:
                        im.thumbnail((768, 768), Image.Resampling.LANCZOS)
                    im.save(out_path, format="JPEG", quality=92)
            except Exception:
                continue

            counts[mapped] += 1
            rows.append({
                "source": "dermnet",
                "group_id": f"dn_{mapped}_{p_idx}_{r_idx}",
                "raw_label": raw_name,
                "label": mapped,
                "fitzpatrick_scale": -1,
                "cleanpatrick_label_error": 0,
                "image_path": str(out_path),
            })
        del df

    print(f"[DermNet Targeted] Extracted {len(rows)} images: {dict(counts)}", flush=True)
    return rows


def verify_and_deduplicate(rows: List[Dict]) -> pd.DataFrame:
    """Verify PIL readability and deduplicate exact SHA-256 and perceptual aHash across ALL sources."""
    seen_sha = set()
    seen_ahash_group: Dict[str, str] = {}
    clean_rows: List[Dict] = []
    corrupt = 0
    exact_dups = 0
    near_dups = 0

    for row in rows:
        p = Path(row["image_path"])
        if not p.exists():
            corrupt += 1
            continue
        try:
            raw_bytes = p.read_bytes()
            im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
            if min(im.size) < 48:
                corrupt += 1
                continue
            sha, ahash = _compute_hashes(im, raw_bytes)
        except Exception:
            corrupt += 1
            continue

        if sha in seen_sha:
            exact_dups += 1
            continue
        seen_sha.add(sha)

        # If a perceptual near-duplicate appears across sources (e.g. DermNet vs Fitzpatrick17k),
        # drop the duplicate so it can NEVER leak across train/val/test!
        if ahash in seen_ahash_group:
            near_dups += 1
            continue
        seen_ahash_group[ahash] = row["group_id"]

        item = dict(row)
        item["sha256"] = sha
        item["ahash"] = ahash
        clean_rows.append(item)

    print(
        f"[VERIFY] Kept {len(clean_rows)} verified unique images "
        f"(dropped {corrupt} corrupt/tiny, {exact_dups} exact dups, {near_dups} perceptual near-dups).",
        flush=True,
    )
    return pd.DataFrame(clean_rows)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    all_rows: List[Dict] = []
    all_rows.extend(build_fitzpatrick17k_rows())
    all_rows.extend(build_scin_rows())
    all_rows.extend(build_pad_ufes_rows())
    all_rows.extend(build_dermnet_targeted_rows())

    df = verify_and_deduplicate(all_rows)
    df = df[df["label"].isin(CLINICAL_CLASSES)].reset_index(drop=True)

    manifest_path = OUT_DIR / "manifest.csv"
    df.to_csv(manifest_path, index=False)

    per_class_imgs = df["label"].value_counts().sort_index().to_dict()
    per_class_groups = df.groupby("label")["group_id"].nunique().sort_index().to_dict()
    per_source = df["source"].value_counts().to_dict()
    per_fitz = {str(k): int(v) for k, v in df["fitzpatrick_scale"].value_counts().sort_index().items()}

    summary = {
        "total_images": int(len(df)),
        "total_unique_groups": int(df["group_id"].nunique()),
        "num_conditions": int(df["label"].nunique()),
        "sources": {k: int(v) for k, v in per_source.items()},
        "fitzpatrick_distribution": per_fitz,
        "per_class_images": {k: int(v) for k, v in per_class_imgs.items()},
        "per_class_groups": {k: int(v) for k, v in per_class_groups.items()},
        "elapsed_seconds": round(time.time() - t0, 1),
    }
    (OUT_DIR / "dataset_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Clean up large temporary parquet files after successful extraction to keep disk tidy
    for pq in list(FITZ_DIR.glob("*.parquet")) + list(DERMNET_DIR.glob("*.parquet")):
        pq.unlink(missing_ok=True)

    print(
        f"\n[DONE] Built 50+ condition manifest at {manifest_path}: "
        f"{summary['total_images']} verified images across {summary['num_conditions']} conditions "
        f"({summary['total_unique_groups']} unique patient/clique groups) in {summary['elapsed_seconds']}s.",
        flush=True,
    )
    sparse = [(k, v) for k, v in per_class_groups.items() if v < 20]
    if sparse:
        print(f"[NOTE] Classes with <20 groups: {sparse}", flush=True)


if __name__ == "__main__":
    main()
