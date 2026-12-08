"""
Verification tests for Render 512 MB RAM optimization:
  1. Zero heavy ML/PDF imports (`torch`, `torchvision`, `cv2`, `numpy`, `pandas`,
     `sklearn`, `matplotlib`, `transformers`, `fpdf`) loaded at FastAPI startup.
  2. Strict lazy loading: `models_in_memory == []` at startup, loads ONLY the
     requested Stage-2 mode on prediction, and evicts LRU Stage-2 slots when
     `MAX_CACHED_VISION_MODELS=1`.
  3. Production env defaults (`APP_ENV=production`): Personal Bot (`ENABLE_PERSONAL_BOT`)
     and Offline NLLB-200 Translator (`ENABLE_OFFLINE_TRANSLATOR`) disabled by default,
     preserving Assistant API via zero-RAM offline clinical dermatology engine.
  4. `backend/requirements.txt` uses CPU-only PyTorch index and pins `+cpu` wheels.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_requirements_uses_cpu_only_pytorch_and_render_yaml_configured():
    req = (PROJECT_ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")
    assert "https://download.pytorch.org/whl/cpu" in req
    assert "+cpu" in req
    assert "torch==" in req and "torchvision==" in req
    # Heavy optional LLM/training packages must be separated into requirements-optional.txt
    assert "transformers" not in [
        line.strip().split(">")[0].split("=")[0]
        for line in req.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert (PROJECT_ROOT / "backend" / "requirements-optional.txt").exists()

    render_yaml = (PROJECT_ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "ENABLE_PERSONAL_BOT" in render_yaml
    assert "LAZY_LOAD_MODELS" in render_yaml
    assert "MAX_CACHED_VISION_MODELS" in render_yaml
    assert "--workers 1" in render_yaml


def test_startup_defers_heavy_imports_and_production_lazy_lru_eviction():
    """Run in a clean subprocess with APP_ENV=production to verify true zero-torch startup."""
    script = r"""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path('backend').resolve()))

from fastapi.testclient import TestClient
from app.main import app

heavy = ['torch', 'torchvision', 'cv2', 'numpy', 'pandas', 'sklearn', 'matplotlib', 'transformers', 'peft', 'fpdf']
with TestClient(app) as client:
    h = client.get('/api/health').json()
    m = client.get('/api/model-info').json()
    k = client.get('/api/knowledge?lang=ta').json()
    a = client.post('/api/assistant/chat', json={'message': 'What is psoriasis?', 'language': 'en'}).json()
    st = client.get('/api/assistant/status').json()

    leaked = [p for p in heavy if p in sys.modules]
    assert not leaked, f"Heavy modules eagerly imported at startup: {leaked}"
    assert h['status'] == 'healthy' and h['model_loaded'] is True
    assert m['lazy_loading'] is True and m['models_in_memory'] == []
    assert k['clinical_count'] >= 50
    assert st['local_llm_enabled'] is False and st['offline_translator_enabled'] is False
    assert a['mode'] == 'offline_clinical_engine'

    img_bytes = Path('tests/fixtures/sample_lesion_bkl.jpg').read_bytes()
    r1 = client.post('/api/analyze?mode=clinical', files={'file': ('c.jpg', img_bytes, 'image/jpeg')})
    assert r1.status_code == 200, r1.text
    id1 = r1.json()['id']
    assert client.get('/api/model-info').json()['models_in_memory'] == ['normal_vs_lesion', 'clinical']

    r2 = client.post('/api/analyze?mode=dermoscopic', files={'file': ('d.jpg', img_bytes, 'image/jpeg')})
    assert r2.status_code == 200, r2.text
    id2 = r2.json()['id']
    assert client.get('/api/model-info').json()['models_in_memory'] == ['normal_vs_lesion', 'dermoscopic']

    client.delete(f'/api/history/{id1}')
    client.delete(f'/api/history/{id2}')
print('RENDER_512MB_SUBPROCESS_OK')
"""
    env = dict(**__import__("os").environ)
    env["APP_ENV"] = "production"
    env["LAZY_LOAD_MODELS"] = "true"
    env["MAX_CACHED_VISION_MODELS"] = "1"
    env.pop("ENABLE_PERSONAL_BOT", None)
    env.pop("ENABLE_OFFLINE_TRANSLATOR", None)

    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "RENDER_512MB_SUBPROCESS_OK" in proc.stdout
