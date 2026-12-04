"""
Approved Normal-Skin / Face Dataset Downloader, Verifier & Deduplicator.

Downloads a balanced, properly licensed subset of:
  - FairFace (Karkkainen & Joo, WACV 2021)
    Source: https://huggingface.co/datasets/HuggingFaceM4/FairFace
    License: CC BY 4.0 (Creative Commons Attribution 4.0 International — allows
             research, educational, and commercial use with attribution)

Includes BOTH official FairFace framings:
  - `1.25` padding: full face / head-and-shoulders portraits (matches real webcam/phone selfies)
  - `0.25` padding: tight facial skin crops (matches close-up normal facial skin)

Strict zero-leakage & data quality guarantees:
  1. Train images are drawn EXCLUSIVELY from FairFace's official `train` split.
  2. Validation and independent Test images are drawn EXCLUSIVELY from FairFace's
     official `validation` split, partitioned 50/50 by person row index consistently
     across `1.25` and `0.25` framings so NO person appears in both val and test.
  3. Balanced equally across all 7 FairFace racial/skin-tone groups (including
     Indian, White, Black, East Asian, Southeast Asian, Middle Eastern, Latino).
  4. Verifies every decoded image via PIL and removes exact (SHA-256) and
     near-duplicate (64-bit perceptual aHash) images across splits.
"""

from __future__ import annotations

import hashlib
import io
import json
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Set

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data" / "normal_skin"
PARQUET_CACHE_DIR = DATA_DIR / "parquet_cache"
IMAGES_DIR = DATA_DIR / "images"

FAIRFACE_PARQUET_URLS = {
    ("1.25", "train"): "https://huggingface.co/api/datasets/HuggingFaceM4/FairFace/parquet/1.25/train/0.parquet",
    ("1.25", "validation"): "https://huggingface.co/api/datasets/HuggingFaceM4/FairFace/parquet/1.25/validation/0.parquet",
    ("0.25", "train"): "https://huggingface.co/api/datasets/HuggingFaceM4/FairFace/parquet/0.25/train/0.parquet",
    ("0.25", "validation"): "https://huggingface.co/api/datasets/HuggingFaceM4/FairFace/parquet/0.25/validation/0.parquet",
}

RACE_NAMES = {
    0: "East Asian",
    1: "Indian",
    2: "Black",
    3: "White",
    4: "Middle Eastern",
    5: "Latino_Hispanic",
    6: "Southeast Asian",
}

DATASET_CITATION = {
    "name": "FairFace (Balanced Face Attribute & Normal Facial Skin Reference)",
    "authors": "Kimmo Karkkainen, Jungseock Joo",
    "year": 2021,
    "venue": "IEEE/CVF WACV 2021",
    "source_url": "https://huggingface.co/datasets/HuggingFaceM4/FairFace",
    "license": "CC BY 4.0 (Creative Commons Attribution 4.0 International)",
    "framings": ["1.25 (portrait face framing)", "0.25 (tight facial skin framing)"],
    "note": (
        "General-population CC BY 4.0 face photographs balanced across 7 racial/skin-tone "
        "groups (including Indian skin tones). Represents unremarkable/normal facial skin "
        "photographs, NOT dermatologist-biopsied disease-free guarantees."
    ),
}


def _download_file(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1_000_000:
        print(f"[CACHE] Using existing {dest.name} ({dest.stat().st_size / 1e6:.1f} MB)", flush=True)
        return dest

    print(f"[DOWNLOAD] Fetching {url} -> {dest.name} ...", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "DermaScan-AI/2.0"})
    tmp = dest.with_suffix(".tmp")
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
        print(
            f"[DOWNLOAD] Completed {dest.name}: {done / 1e6:.1f} MB"
            + (f" / {total / 1e6:.1f} MB" if total else ""),
            flush=True,
        )
    tmp.replace(dest)
    return dest


def _compute_ahash(pil_img: Image.Image) -> str:
    gray = pil_img.convert("L").resize((8, 8), Image.Resampling.BILINEAR)
    arr = np.asarray(gray, dtype=np.float32)
    bits = (arr >= arr.mean()).flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return f"{val:016x}"


def _extract_image_bytes(img_cell) -> bytes:
    if isinstance(img_cell, dict) and img_cell.get("bytes"):
        return bytes(img_cell["bytes"])
    if isinstance(img_cell, (bytes, bytearray)):
        return bytes(img_cell)
    raise ValueError("Unsupported parquet image cell format")


def download_and_prepare_normal_skin(
    train_per_race_per_framing: int = 300,
    val_per_race_per_framing: int = 70,
    test_per_race_per_framing: int = 70,
) -> Dict:
    """
    Download FairFace (CC BY 4.0) parquet shards, extract balanced normal-skin
    samples across all 7 racial/skin-tone groups and both framings, deduplicate,
    and write `data/normal_skin/manifest.csv`.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PARQUET_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    parquet_paths: Dict[tuple, Path] = {}
    for (framing, hf_split), url in FAIRFACE_PARQUET_URLS.items():
        fname = f"fairface_{framing.replace('.', '_')}_{hf_split}_0.parquet"
        parquet_paths[(framing, hf_split)] = _download_file(url, PARQUET_CACHE_DIR / fname)

    records: List[Dict] = []
    seen_sha256: Set[str] = set()
    seen_ahash: Set[str] = set()
    dup_skipped = 0
    corrupt_skipped = 0

    # 1. Process official FairFace `train` split (disjoint from validation/test)
    #    Use deterministic person row indices so `1.25` and `0.25` track exact group_id.
    for framing in ("1.25", "0.25"):
        table = pq.read_table(parquet_paths[(framing, "train")], columns=["image", "race", "age", "gender"])
        races = table["race"].to_pylist()
        images_col = table["image"].to_pylist()
        counts_per_race: Counter = Counter()

        for row_idx, (img_cell, race_id) in enumerate(zip(images_col, races)):
            race_int = int(race_id) if race_id is not None else -1
            if race_int not in RACE_NAMES:
                continue
            if counts_per_race[race_int] >= train_per_race_per_framing:
                if len(counts_per_race) == len(RACE_NAMES) and all(
                    v >= train_per_race_per_framing for v in counts_per_race.values()
                ):
                    break
                continue

            try:
                raw_bytes = _extract_image_bytes(img_cell)
                sha = hashlib.sha256(raw_bytes).hexdigest()
                if sha in seen_sha256:
                    dup_skipped += 1
                    continue

                with Image.open(io.BytesIO(raw_bytes)) as im:
                    im.verify()
                with Image.open(io.BytesIO(raw_bytes)) as im:
                    rgb = im.convert("RGB")
                    if min(rgb.size) < 64:
                        corrupt_skipped += 1
                        continue
                    ah = _compute_ahash(rgb)
                    if ah in seen_ahash:
                        dup_skipped += 1
                        continue

                    img_id = f"ff_{framing.replace('.', '_')}_train_{row_idx:06d}"
                    out_path = IMAGES_DIR / f"{img_id}.jpg"
                    if not out_path.exists():
                        rgb.save(out_path, format="JPEG", quality=92)
            except Exception:
                corrupt_skipped += 1
                continue

            seen_sha256.add(sha)
            seen_ahash.add(ah)
            counts_per_race[race_int] += 1
            records.append({
                "image_id": img_id,
                "image_path": str(out_path),
                "split": "train",
                "group_id": f"fairface_train_{row_idx:06d}",
                "framing": framing,
                "race": RACE_NAMES[race_int],
                "source": "FairFace",
                "license": "CC BY 4.0",
                "sha256": sha,
            })

        print(
            f"[EXTRACT] FairFace train framing={framing}: {sum(counts_per_race.values())} images "
            f"(per race: {dict(sorted(counts_per_race.items()))})",
            flush=True,
        )

    # 2. Process official FairFace `validation` split -> strictly disjoint person-level val & test!
    #    First assign each person row_idx in validation to either 'val' or 'test' once using framing 1.25.
    val_table_125 = pq.read_table(parquet_paths[("1.25", "validation")], columns=["race"])
    val_races_125 = val_table_125["race"].to_pylist()

    row_to_split: Dict[int, str] = {}
    val_quota = defaultdict(int)
    test_quota = defaultdict(int)
    # Oversample candidate rows slightly (+15%) to allow for any dedup skips
    val_target = int(val_per_race_per_framing * 1.15)
    test_target = int(test_per_race_per_framing * 1.15)

    for row_idx, race_id in enumerate(val_races_125):
        race_int = int(race_id) if race_id is not None else -1
        if race_int not in RACE_NAMES:
            continue
        if val_quota[race_int] < val_target and (val_quota[race_int] <= test_quota[race_int]):
            row_to_split[row_idx] = "val"
            val_quota[race_int] += 1
        elif test_quota[race_int] < test_target:
            row_to_split[row_idx] = "test"
            test_quota[race_int] += 1

    for framing in ("1.25", "0.25"):
        table = pq.read_table(parquet_paths[(framing, "validation")], columns=["image", "race"])
        races = table["race"].to_pylist()
        images_col = table["image"].to_pylist()
        saved_counts: Dict[tuple, int] = defaultdict(int)

        for row_idx, split_name in sorted(row_to_split.items()):
            if row_idx >= len(races):
                continue
            race_int = int(races[row_idx]) if races[row_idx] is not None else -1
            if race_int not in RACE_NAMES:
                continue
            limit = val_per_race_per_framing if split_name == "val" else test_per_race_per_framing
            if saved_counts[(split_name, race_int)] >= limit:
                continue

            try:
                raw_bytes = _extract_image_bytes(images_col[row_idx])
                sha = hashlib.sha256(raw_bytes).hexdigest()
                if sha in seen_sha256:
                    dup_skipped += 1
                    continue

                with Image.open(io.BytesIO(raw_bytes)) as im:
                    im.verify()
                with Image.open(io.BytesIO(raw_bytes)) as im:
                    rgb = im.convert("RGB")
                    if min(rgb.size) < 64:
                        corrupt_skipped += 1
                        continue
                    ah = _compute_ahash(rgb)
                    if ah in seen_ahash:
                        dup_skipped += 1
                        continue

                    img_id = f"ff_{framing.replace('.', '_')}_{split_name}_{row_idx:06d}"
                    out_path = IMAGES_DIR / f"{img_id}.jpg"
                    if not out_path.exists():
                        rgb.save(out_path, format="JPEG", quality=92)
            except Exception:
                corrupt_skipped += 1
                continue

            seen_sha256.add(sha)
            seen_ahash.add(ah)
            saved_counts[(split_name, race_int)] += 1
            records.append({
                "image_id": img_id,
                "image_path": str(out_path),
                "split": split_name,
                "group_id": f"fairface_val_{row_idx:06d}",
                "framing": framing,
                "race": RACE_NAMES[race_int],
                "source": "FairFace",
                "license": "CC BY 4.0",
                "sha256": sha,
            })

        v_tot = sum(v for (sp, _), v in saved_counts.items() if sp == "val")
        t_tot = sum(v for (sp, _), v in saved_counts.items() if sp == "test")
        print(f"[EXTRACT] FairFace held-out framing={framing}: val={v_tot}, test={t_tot}", flush=True)

    df = pd.DataFrame(records)

    # Strict person-level leak-free assertions
    train_groups = set(df[df["split"] == "train"]["group_id"])
    val_groups = set(df[df["split"] == "val"]["group_id"])
    test_groups = set(df[df["split"] == "test"]["group_id"])
    assert train_groups.isdisjoint(val_groups), "Leakage between FairFace train and val!"
    assert train_groups.isdisjoint(test_groups), "Leakage between FairFace train and test!"
    assert val_groups.isdisjoint(test_groups), "Leakage between FairFace val and test!"

    manifest_path = DATA_DIR / "manifest.csv"
    df.to_csv(manifest_path, index=False)

    summary = {
        "dataset": DATASET_CITATION,
        "prepared_at": datetime.now(timezone.utc).isoformat(),
        "total_images": int(len(df)),
        "split_counts": df["split"].value_counts().to_dict(),
        "framing_counts": df["framing"].value_counts().to_dict(),
        "race_counts": df["race"].value_counts().to_dict(),
        "unique_person_groups": int(df["group_id"].nunique()),
        "leakage_verified_disjoint_groups": True,
        "duplicates_removed": dup_skipped,
        "corrupted_removed": corrupt_skipped,
    }
    info_path = DATA_DIR / "dataset_info.json"
    info_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[DONE] Saved {len(df)} verified FairFace (CC BY 4.0) normal-skin images to {manifest_path}", flush=True)
    return summary


if __name__ == "__main__":
    download_and_prepare_normal_skin()
