"""
Download the pre-quantized INT8 Offline Personal Bot weights (`merged_int8.safetensors`)
from the DERMASCAN GitHub Release so any installed copy gets the full ChatGPT/Claude-style
14-language offline Personal AI Assistant in one step.
"""

from __future__ import annotations

import os
import subprocess
import sys
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TARGET_PATH = PROJECT_ROOT / "backend" / "saved_model" / "personal_bot" / "merged_int8.safetensors"
DEFAULT_REPO = os.getenv("DERMASCAN_GITHUB_REPO", "abhinivesh07-gif/DERMASCAN-")
RELEASE_TAG = os.getenv("DERMASCAN_RELEASE_TAG", "v2.0.0")


def _detect_github_repo() -> str:
    if os.getenv("DERMASCAN_GITHUB_REPO"):
        return os.environ["DERMASCAN_GITHUB_REPO"].strip()
    try:
        url = subprocess.check_output(
            ["git", "-C", str(PROJECT_ROOT), "remote", "get-url", "origin"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if "github.com" in url:
            part = url.split("github.com")[-1].lstrip(":/").removesuffix(".git")
            if "/" in part:
                return part
    except Exception:
        pass
    return DEFAULT_REPO


def download_personal_bot(repo: str | None = None, tag: str = RELEASE_TAG) -> Path:
    if TARGET_PATH.exists() and TARGET_PATH.stat().st_size > 100 * 1024 * 1024:
        print(f"[OK] Personal Bot INT8 weights already present: {TARGET_PATH} ({TARGET_PATH.stat().st_size / (1024**2):.1f} MB)")
        return TARGET_PATH

    gh_repo = repo or _detect_github_repo()
    url = f"https://github.com/{gh_repo}/releases/download/{tag}/merged_int8.safetensors"
    TARGET_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = TARGET_PATH.with_suffix(".safetensors.part")
    print(f"[DOWNLOAD] Fetching offline Personal Bot INT8 weights from:\n  {url}")

    def _progress(block_num: int, block_size: int, total_size: int) -> None:
        if total_size > 0:
            done = min(total_size, block_num * block_size)
            pct = 100.0 * done / total_size
            mb_done = done / (1024**2)
            mb_tot = total_size / (1024**2)
            print(f"\r  Progress: {pct:5.1f}% ({mb_done:,.1f} / {mb_tot:,.1f} MB)", end="", flush=True)

    try:
        urllib.request.urlretrieve(url, tmp_path, reporthook=_progress)
        print()
        tmp_path.replace(TARGET_PATH)
        print(f"[DONE] Saved Personal Bot INT8 weights -> {TARGET_PATH}")
        return TARGET_PATH
    except Exception as exc:
        tmp_path.unlink(missing_ok=True)
        print(f"\n[WARN] Could not download Personal Bot weights automatically ({exc}).")
        print("       DermaScan AI still works 100% offline for all 65+7 skin models, Grad-CAM,")
        print("       14-language Knowledge & Symptom Guide, PDF reports, and clinical assistant fallback.")
        sys.exit(1)


if __name__ == "__main__":
    download_personal_bot()
