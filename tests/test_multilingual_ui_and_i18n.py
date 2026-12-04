"""Automated verification of DermaScan AI's 14-language UI, logical CSS, RTL config, and SPA routes."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app

FRONTEND_DIR = PROJECT_ROOT / "frontend"
SRC_DIR = FRONTEND_DIR / "src"
LOCALES_DIR = SRC_DIR / "locales"
DIST_DIR = FRONTEND_DIR / "dist"

EXPECTED_LANGUAGES = {
    "en": ("ltr", "latin"),
    "ta": ("ltr", "dravidian"),
    "hi": ("ltr", "indic"),
    "te": ("ltr", "dravidian"),
    "ml": ("ltr", "dravidian"),
    "kn": ("ltr", "dravidian"),
    "bn": ("ltr", "indic"),
    "mr": ("ltr", "indic"),
    "gu": ("ltr", "indic"),
    "pa": ("ltr", "indic"),
    "or": ("ltr", "indic"),
    "as": ("ltr", "indic"),
    "ur": ("ltr", "arabic"),
    "ks": ("ltr", "indic"),
}

SPA_ROUTES = [
    "/",
    "/dashboard",
    "/analyze",
    "/history",
    "/knowledge",
    "/assistant",
    "/auth",
    "/about",
]


def _flatten_keys(obj: dict, prefix: str = "") -> dict[str, object]:
    out: dict[str, object] = {}
    for k, v in obj.items():
        full = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(_flatten_keys(v, full))
        else:
            out[full] = v
    return out


def test_all_14_locales_have_complete_keys_and_valid_direction():
    en_data = json.loads((LOCALES_DIR / "en.json").read_text(encoding="utf-8"))
    en_flat = _flatten_keys(en_data)

    for code, (expected_dir, _script) in EXPECTED_LANGUAGES.items():
        locale_path = LOCALES_DIR / f"{code}.json"
        assert locale_path.exists(), f"Missing locale file: {locale_path}"
        data = json.loads(locale_path.read_text(encoding="utf-8"))

        assert data["meta"]["code"] == code
        assert data["meta"]["dir"] == expected_dir, f"{code} dir mismatch"
        assert data["meta"]["nativeName"].strip(), f"{code} missing nativeName"

        flat = _flatten_keys(data)
        missing = set(en_flat.keys()) - set(flat.keys())
        extra = set(flat.keys()) - set(en_flat.keys())
        assert not missing, f"{code}.json missing keys: {sorted(missing)[:10]}"
        assert not extra, f"{code}.json extra keys: {sorted(extra)[:10]}"

        for key, val in flat.items():
            if isinstance(val, str):
                assert val.strip(), f"{code}.json has empty string for {key}"
            elif isinstance(val, list):
                assert len(val) > 0, f"{code}.json has empty list for {key}"


def test_centralized_i18n_direction_and_zero_component_duplication():
    i18n_src = (SRC_DIR / "i18n" / "index.ts").read_text(encoding="utf-8")
    for code, (expected_dir, expected_script) in EXPECTED_LANGUAGES.items():
        assert f"code: '{code}'" in i18n_src, f"Language {code} missing from LANGUAGES registry"
        assert f"dir: '{expected_dir}'" in i18n_src
        assert f"script: '{expected_script}'" in i18n_src

    assert "export function getDirection(" in i18n_src
    assert "export function isRtlLanguage(" in i18n_src
    assert "document.documentElement.lang = meta.code" in i18n_src
    assert "document.documentElement.dir = meta.dir" in i18n_src
    assert "document.documentElement.dataset.script = meta.script" in i18n_src
    assert "document.body.dir = meta.dir" in i18n_src

    # Verify zero duplicated per-language component files
    for f in SRC_DIR.rglob("*"):
        if f.suffix in {".jsx", ".tsx"}:
            stem = f.stem.lower()
            for suffix in ("_ta", "_te", "_ml", "_kn", "_ur", "_hi", "_bn", "tamil", "telugu", "urdu"):
                assert not stem.endswith(suffix), f"Language-duplicated component found: {f}"


def test_zero_physical_directional_css_and_valid_cross_browser_rules():
    physical_pat = re.compile(
        r"(margin-left|margin-right|padding-left|padding-right|border-left|border-right|"
        r"text-align:\s*(left|right)|\btext-left\b|\btext-right\b|\bml-\d|\bmr-\d|"
        r"\bpl-\d|\bpr-\d|\bborder-l-|\bborder-r-|\brounded-l-|\brounded-r-|"
        r"\brounded-ts-|\brounded-te-|\bspace-x-|\bleft-\d|\bright-\d)"
    )

    offenders: list[str] = []
    for path in SRC_DIR.rglob("*"):
        if path.suffix in {".css", ".jsx", ".tsx"}:
            for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if physical_pat.search(line):
                    offenders.append(f"{path.relative_to(SRC_DIR)}:{idx}: {line.strip()}")

    assert not offenders, "Physical directional CSS found:\n" + "\n".join(offenders)

    css_text = (SRC_DIR / "index.css").read_text(encoding="utf-8")
    assert "padding-inline:" in css_text
    assert "border-inline-start:" in css_text
    assert "font-family: inherit;" in css_text
    assert "letter-spacing: 0 !important;" in css_text
    assert "scrollbar-gutter: stable;" in css_text
    assert "overflow-x: clip;" in css_text

    # Confirm user-facing pages do not use native OS window.confirm / alert popups
    for page_name in ("DashboardPage.jsx", "ResultsPage.jsx", "HistoryPage.jsx"):
        page_src = (SRC_DIR / "pages" / page_name).read_text(encoding="utf-8")
        assert "window.confirm(" not in page_src, f"{page_name} still calls window.confirm()"
        assert "alert(" not in page_src, f"{page_name} still calls alert()"
        assert "ConfirmModal" in page_src, f"{page_name} missing ConfirmModal"


def test_spa_serves_all_routes_and_built_bundle_contains_all_scripts():
    assert (DIST_DIR / "index.html").exists(), "frontend/dist/index.html not built"
    js_bundles = list((DIST_DIR / "assets").glob("*.js"))
    assert js_bundles, "No compiled JS bundle in frontend/dist/assets"
    bundle_text = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in js_bundles)

    for sample in ("தமிழ்", "తెలుగు", "മലയാളം", "ಕನ್ನಡ", "اردو", "हिन्दी", "বাংলা", "मराठी", "ગુજરાતી", "ਪੰਜਾਬੀ", "ଓଡ଼ିଆ", "অসমীয়া", "कॉशुर"):
        assert sample in bundle_text, f"Missing native script {sample} in compiled JS bundle"

    client = TestClient(app)
    for route in SPA_ROUTES:
        resp = client.get(route)
        assert resp.status_code == 200, f"SPA route {route} returned {resp.status_code}"
        assert 'id="root"' in resp.text
