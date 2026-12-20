"""PWA & Official Store Readiness tests for DermaScan AI."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app


client = TestClient(app)


def test_manifest_store_readiness():
    resp = client.get("/manifest.webmanifest")
    assert resp.status_code == 200
    assert "no-cache" in resp.headers.get("cache-control", "").lower()
    data = resp.json()
    assert data["name"] == "DermaScan AI"
    assert data["short_name"] == "DermaScan"
    assert data["display"] == "standalone"
    assert data["prefer_related_applications"] is False
    assert data["launch_handler"]["client_mode"] == "focus-existing"
    assert data["lang"] == "en"

    icon_sizes = {icon["sizes"] for icon in data.get("icons", [])}
    assert "192x192" in icon_sizes
    assert "512x512" in icon_sizes

    form_factors = {s["form_factor"] for s in data.get("screenshots", [])}
    assert "narrow" in form_factors
    assert "wide" in form_factors

    for s in data["screenshots"]:
        sr = client.get(s["src"])
        assert sr.status_code == 200, f"Missing manifest screenshot: {s['src']}"


def test_service_worker_and_offline_fallback():
    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert "no-cache" in sw.headers.get("cache-control", "").lower()
    assert "/offline.html" in sw.text
    assert "dermascan-offline-v4" in sw.text

    off = client.get("/offline.html")
    assert off.status_code == 200
    assert "no-cache" in off.headers.get("cache-control", "").lower()
    assert "DermaScan" in off.text


def test_assetlinks_default_and_configured(monkeypatch):
    monkeypatch.delenv("ANDROID_PACKAGE_NAME", raising=False)
    monkeypatch.delenv("ANDROID_SHA256_CERT_FINGERPRINT", raising=False)
    r_empty = client.get("/.well-known/assetlinks.json")
    assert r_empty.status_code == 200
    assert r_empty.json() == []

    monkeypatch.setenv("ANDROID_PACKAGE_NAME", "com.dermascan.ai")
    monkeypatch.setenv("ANDROID_SHA256_CERT_FINGERPRINT", "AA:BB:CC:DD")
    r_cfg = client.get("/.well-known/assetlinks.json")
    assert r_cfg.status_code == 200
    payload = r_cfg.json()
    assert len(payload) == 1
    assert payload[0]["relation"] == ["delegate_permission/common.handle_all_urls"]
    assert payload[0]["target"] == {
        "namespace": "android_app",
        "package_name": "com.dermascan.ai",
        "sha256_cert_fingerprints": ["AA:BB:CC:DD"],
    }
