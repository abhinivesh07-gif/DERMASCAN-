"""
DermaScan AI — Single-Command Application Launcher.

Usage:
    python run.py              # Builds frontend if needed & serves full offline app on http://127.0.0.1:8000
    python run.py --dev        # Runs FastAPI backend (8000) + Vite React dev server (5173) concurrently
    python run.py --no-browser # Starts server without opening a browser tab
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
BACKEND_DIR = PROJECT_ROOT / "backend"
FRONTEND_DIR = PROJECT_ROOT / "frontend"
FRONTEND_DIST = FRONTEND_DIR / "dist"


def _find_npm() -> str | None:
    candidates = [
        shutil.which("npm.cmd"),
        shutil.which("npm"),
        str(Path.home() / ".local" / "node" / "npm.cmd"),
        r"C:\Program Files\nodejs\npm.cmd",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    return None


def _env_with_node() -> dict[str, str]:
    env = os.environ.copy()
    local_node = Path.home() / ".local" / "node"
    if local_node.exists():
        env["PATH"] = str(local_node) + os.pathsep + env.get("PATH", "")
    return env


def ensure_frontend_built() -> None:
    if (FRONTEND_DIST / "index.html").exists():
        return
    npm = _find_npm()
    if not npm:
        print("[WARN] npm not found and frontend/dist missing. Serving backend API only.")
        return
    env = _env_with_node()
    if not (FRONTEND_DIR / "node_modules").exists():
        print("[SETUP] Installing frontend dependencies...")
        subprocess.run([npm, "install"], cwd=str(FRONTEND_DIR), env=env, check=True)
    print("[BUILD] Building offline React production bundle...")
    subprocess.run([npm, "run", "build"], cwd=str(FRONTEND_DIR), env=env, check=True)


def _open_browser_delayed(url: str, delay: float = 2.5) -> None:
    time.sleep(delay)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch DermaScan AI (100% Offline Localhost)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8080))))
    parser.add_argument("--dev", action="store_true", help="Also start Vite dev server on port 5173")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    sys.path.insert(0, str(BACKEND_DIR))

    if not args.dev:
        ensure_frontend_built()

    vite_proc = None
    target_url = f"http://{args.host}:{args.port}"

    if args.dev:
        npm = _find_npm()
        if npm:
            print("[DEV] Starting Vite frontend dev server on http://127.0.0.1:5173 ...")
            vite_proc = subprocess.Popen(
                [npm, "run", "dev"],
                cwd=str(FRONTEND_DIR),
                env=_env_with_node(),
            )
            target_url = "http://127.0.0.1:5173"
        else:
            print("[WARN] npm not found; falling back to single-port production mode.")

    print("\n" + "=" * 66)
    print("  DERMASCAN AI — OFFLINE INTELLIGENT SKIN CONDITION RECOGNITION")
    print("=" * 66)
    print(f"  Application URL : {target_url}")
    print(f"  API Docs (Local): http://{args.host}:{args.port}/docs")
    print("  Offline Mode    : Active (No internet or external API keys needed)")
    print("=" * 66 + "\n")

    if not args.no_browser:
        threading.Thread(target=_open_browser_delayed, args=(target_url,), daemon=True).start()

    try:
        import uvicorn

        uvicorn.run(
            "app.main:app",
            host=args.host,
            port=args.port,
            reload=args.dev,
            app_dir=str(BACKEND_DIR),
        )
    finally:
        if vite_proc is not None and vite_proc.poll() is None:
            vite_proc.terminate()


if __name__ == "__main__":
    main()
