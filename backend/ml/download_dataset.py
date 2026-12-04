"""
HAM10000 Official Dataset Downloader & Inspector (Harvard Dataverse).

Dataset citation:
Tschandl, P., Rosendahl, C., & Kittler, H. (2018).
The HAM10000 dataset, a large collection of multi-source dermatoscopic images
of common pigmented skin lesions. Scientific Data, 5, 180161.
DOI: https://doi.org/10.7910/DVN/DBW86T
"""

import os
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data" / "ham10000"
IMAGES_DIR = DATA_DIR / "images"

DATAVERSE_FILES = [
    (
        "HAM10000_metadata.csv",
        "https://dataverse.harvard.edu/api/access/datafile/4338392?format=original",
    ),
    (
        "HAM10000_images_part_1.zip",
        "https://dataverse.harvard.edu/api/access/datafile/3172585",
    ),
    (
        "HAM10000_images_part_2.zip",
        "https://dataverse.harvard.edu/api/access/datafile/3172584",
    ),
]


def download_file(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 10_000:
        print(f"[SKIP] {dest.name} already downloaded ({dest.stat().st_size / 1e6:.1f} MB)", flush=True)
        return

    print(f"[DOWNLOAD] {dest.name} from Harvard Dataverse...", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "DermaScan-AI/1.0"})
    t0 = time.time()
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp_path, "wb") as out:
        total = int(resp.headers.get("Content-Length", 0))
        done = 0
        last_report = 0
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if total and (done - last_report) >= 150 * 1024 * 1024:
                pct = 100.0 * done / total
                print(f"  {dest.name}: {done / 1e6:.1f} / {total / 1e6:.1f} MB ({pct:.1f}%)", flush=True)
                last_report = done
    tmp_path.replace(dest)
    elapsed = time.time() - t0
    print(f"[OK] Downloaded {dest.name} ({dest.stat().st_size / 1e6:.1f} MB) in {elapsed:.1f}s", flush=True)


def extract_zip(zip_path: Path, target_dir: Path, remove_after: bool = True) -> None:
    print(f"[EXTRACT] {zip_path.name} -> {target_dir}", flush=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(target_dir)
    if remove_after:
        zip_path.unlink(missing_ok=True)
        print(f"[CLEANUP] Removed archive {zip_path.name}", flush=True)


def inspect_dataset() -> None:
    import csv
    from collections import Counter

    meta_path = DATA_DIR / "HAM10000_metadata.csv"
    if not meta_path.exists():
        print("[ERROR] Metadata file not found.", flush=True)
        sys.exit(1)

    with open(meta_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    columns = list(rows[0].keys()) if rows else []
    dx_counts = Counter(r["dx"] for r in rows)
    lesion_ids = {r["lesion_id"] for r in rows}
    dx_types = Counter(r["dx_type"] for r in rows)
    existing_images = sum(1 for r in rows if (IMAGES_DIR / f"{r['image_id']}.jpg").exists())

    print("\n=== HAM10000 DATASET INSPECTION REPORT ===", flush=True)
    print(f"Metadata path   : {meta_path}", flush=True)
    print(f"Columns         : {columns}", flush=True)
    print(f"Total rows      : {len(rows)}", flush=True)
    print(f"Unique lesions  : {len(lesion_ids)} (used for leak-free Group splitting)", flush=True)
    print(f"Images verified : {existing_images} / {len(rows)}", flush=True)
    print("Diagnosis (dx) class distribution:", flush=True)
    for k, v in dx_counts.most_common():
        print(f"  {k:6s}: {v:5d} ({100.0 * v / len(rows):.2f}%)", flush=True)
    print(f"Verification types (dx_type): {dict(dx_types)}", flush=True)
    print("==========================================\n", flush=True)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    existing_jpgs = len(list(IMAGES_DIR.glob("*.jpg")))
    if existing_jpgs >= 10015 and (DATA_DIR / "HAM10000_metadata.csv").exists():
        print(f"[SKIP] HAM10000 already extracted ({existing_jpgs} images).", flush=True)
        inspect_dataset()
        return

    for fname, url in DATAVERSE_FILES:
        dest = DATA_DIR / fname
        download_file(url, dest)

    for zname in ["HAM10000_images_part_1.zip", "HAM10000_images_part_2.zip"]:
        zpath = DATA_DIR / zname
        if zpath.exists():
            extract_zip(zpath, IMAGES_DIR, remove_after=True)

    inspect_dataset()


if __name__ == "__main__":
    main()
