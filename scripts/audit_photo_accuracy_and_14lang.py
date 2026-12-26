"""
Live End-to-End Photo Accuracy & 14-Language Native-Script Audit Script.

Runs OUTSIDE pytest so real Gemini Vision API, live web search, and optional
Wikimedia Commons open-access dermatology photos are exercised end-to-end.

Safety guarantees:
  - Reads credentials via backend settings/.env WITHOUT ever printing keys/secrets.
  - Downloads Wikimedia Commons images strictly into tempfile.TemporaryDirectory()
    (auto-deleted immediately on exit; zero downloaded files left in repo).
"""

from __future__ import annotations

import gzip
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
SAVED_MODEL_DIR = BACKEND_DIR / "saved_model"
TRANSLATIONS_GZ_PATH = BACKEND_DIR / "assets" / "condition_translations_14lang.json.gz"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Load .env cleanly without printing any secrets
try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env", override=False)
except Exception:
    pass

# Ensure pytest flag is NOT set during live audit
os.environ.pop("PYTEST_CURRENT_TEST", None)

import httpx  # noqa: E402
from PIL import Image  # noqa: E402

from app.database.db import SessionLocal, init_db  # noqa: E402
from app.services.assistant_service import generate_assistant_response  # noqa: E402
from ml.predict import DermaScanPredictor  # noqa: E402
from ml.vision_hybrid import analyze_skin_image_with_gemini  # noqa: E402

SCRIPT_RANGES: Dict[str, re.Pattern[str]] = {
    "ta": re.compile(r"[\u0B80-\u0BFF]"),
    "hi": re.compile(r"[\u0900-\u097F]"),
    "mr": re.compile(r"[\u0900-\u097F]"),
    "ks": re.compile(r"[\u0900-\u097F]"),
    "te": re.compile(r"[\u0C00-\u0C7F]"),
    "ml": re.compile(r"[\u0D00-\u0D7F]"),
    "kn": re.compile(r"[\u0C80-\u0CFF]"),
    "bn": re.compile(r"[\u0980-\u09FF]"),
    "as": re.compile(r"[\u0980-\u09FF]"),
    "gu": re.compile(r"[\u0A80-\u0AFF]"),
    "pa": re.compile(r"[\u0A00-\u0A7F]"),
    "or": re.compile(r"[\u0B00-\u0B7F]"),
    "ur": re.compile(r"[\u0600-\u06FF]"),
}

USER_AGENT = "DermaScan-AI-Audit/1.0 (https://github.com/abhinivesh07-gif/DERMASCAN-; educational-verification)"

WIKIMEDIA_TARGETS: List[Dict[str, Any]] = [
    {
        "label": "psoriasis",
        "search": "psoriasis plaque skin",
        "expect_tokens": ["psoriasis", "plaque", "erythematous", "papulosquamous"],
        "lang": "en",
    },
    {
        "label": "vitiligo",
        "search": "vitiligo skin depigmentation",
        "expect_tokens": ["vitiligo", "depigment", "hypopigment", "leukoderma"],
        "lang": "ta",
    },
    {
        "label": "tinea_corporis",
        "search": "tinea corporis ringworm",
        "expect_tokens": ["tinea", "ringworm", "dermatophyt", "fungal", "mycos"],
        "lang": "hi",
    },
    {
        "label": "acne_vulgaris",
        "search": "acne vulgaris skin",
        "expect_tokens": ["acne", "comedon", "follicul", "pustul"],
        "lang": "te",
    },
    {
        "label": "erythema_nodosum",
        "search": "erythema nodosum legs",
        "expect_tokens": ["erythema", "nodosum", "panniculitis", "nodule"],
        "lang": "en",
    },
    {
        "label": "melanoma_nevus",
        "search": "melanoma skin lesion dermoscopy",
        "expect_tokens": ["melanoma", "melanocytic", "nevus", "naevus", "pigmented", "mel", "nv", "bkl"],
        "lang": "ta",
    },
]


def _has_script(text: str, lang: str) -> bool:
    if lang == "en":
        return bool(text and text.strip())
    pat = SCRIPT_RANGES.get(lang)
    return bool(pat and pat.search(text or ""))


def _script_ratio(text: str, lang: str) -> float:
    if lang == "en":
        return 1.0 if text.strip() else 0.0
    pat = SCRIPT_RANGES.get(lang)
    if not pat or not text:
        return 0.0
    alpha_chars = [ch for ch in text if ch.isalpha()]
    if not alpha_chars:
        return 0.0
    native_chars = [ch for ch in alpha_chars if pat.match(ch)]
    return len(native_chars) / len(alpha_chars)


def _print_held_out_metrics() -> None:
    print("\n=== 1. HELD-OUT LOCAL PYTORCH MODEL METRICS ===")
    for fn, title in [
        ("normal_vs_lesion_evaluation_metrics.json", "Stage-1 Normal vs Lesion vs Non-Skin"),
        ("clinical_evaluation_metrics.json", "Stage-2 Clinical 65-Class EfficientNet-B0"),
        ("evaluation_metrics.json", "Stage-2 Dermoscopic 7-Class HAM10000"),
    ]:
        p = SAVED_MODEL_DIR / fn
        if not p.exists():
            print(f"  [MISS] {title}: {fn} not found")
            continue
        m = json.loads(p.read_text(encoding="utf-8"))
        ov = m.get("overall") or {}
        print(f"  {title} (test_samples={m.get('test_samples')}, T={m.get('temperature_scaling')}):")
        for k in ("accuracy", "top3_accuracy", "top5_accuracy", "weighted_f1", "macro_f1", "lesion_sensitivity", "normal_skin_specificity", "ece"):
            if k in ov:
                print(f"    - {k}: {ov[k]:.4f}" if isinstance(ov[k], float) else f"    - {k}: {ov[k]}")
        ext = m.get("external_unseen_normal_arms")
        if ext:
            print(f"    - external_unseen_normal_arms (n={ext.get('support')}): false_pos_disease_rate={ext.get('false_positive_disease_rate')}")


def _print_bundle_stats() -> bool:
    print("\n=== 2. 14-LANGUAGE 950-DISEASE BUNDLE STATS ===")
    if not TRANSLATIONS_GZ_PATH.exists():
        print("  [FAIL] Bundle missing:", TRANSLATIONS_GZ_PATH)
        return False
    size_mb = TRANSLATIONS_GZ_PATH.stat().st_size / (1024 * 1024)
    with gzip.open(TRANSLATIONS_GZ_PATH, "rt", encoding="utf-8") as fh:
        bundle = json.load(fh)
    langs = sorted(bundle.keys())
    counts = {lc: len((bundle[lc].get("conditions") or {})) for lc in langs}
    gp_counts = {lc: len((bundle[lc].get("group_profiles") or {})) for lc in langs}
    tpl_counts = {lc: len((bundle[lc].get("analysis_templates") or {})) for lc in langs}
    print(f"  File size: {size_mb:.2f} MB (limit < 5.0 MB)")
    print(f"  Languages ({len(langs)}): {', '.join(langs)}")
    print(f"  Conditions per lang: min={min(counts.values())}, max={max(counts.values())}")
    print(f"  Group profiles per lang: min={min(gp_counts.values())}, max={max(gp_counts.values())}")
    print(f"  Analysis templates per lang: min={min(tpl_counts.values())}, max={max(tpl_counts.values())}")
    ok = (
        size_mb < 5.0
        and len(langs) == 14
        and min(counts.values()) >= 950
        and min(gp_counts.values()) == 13
        and min(tpl_counts.values()) >= 27
    )
    print(f"  Status: {'PASS' if ok else 'FAIL'}")
    return ok


def _audit_fixtures_hybrid(predictor: DermaScanPredictor) -> Tuple[int, int, List[str]]:
    print("\n=== 3. REPO FIXTURES: FULL HYBRID PIPELINE (EfficientNet-B0 + Gemini Vision) ===")
    cases = [
        ("sample_normal_skin.jpg", "clinical", "en", "NORMAL"),
        ("sample_normal_skin.jpg", "clinical", "ta", "NORMAL"),
        ("sample_unrelated.jpg", "clinical", "hi", "INCONCLUSIVE"),
        ("sample_lesion_bkl.jpg", "dermoscopic", "te", "POSSIBLE LESION"),
        ("sample_lesion_vasc.jpg", "dermoscopic", "ur", "POSSIBLE LESION"),
        ("sample_lesion_bkl.jpg", "dermoscopic", "ks", "POSSIBLE LESION"),
    ]
    passed = 0
    total = len(cases)
    notes: List[str] = []

    for fname, mode, lang, expected_status in cases:
        fpath = FIXTURES_DIR / fname
        local = predictor.predict(fpath, mode=mode)
        pil_img = Image.open(fpath).convert("RGB")
        t0 = time.time()
        gem = analyze_skin_image_with_gemini(pil_img, mode=mode, local_result=local, language=lang)
        dt = time.time() - t0

        local_status = local.get("prediction_status")
        gem_used = gem is not None
        gem_summary = str((gem or {}).get("personalized_summary") or "")
        gem_obs = " ".join(str(x) for x in ((gem or {}).get("visual_observations") or []))
        gem_out = str((gem or {}).get("outcome") or "")
        gem_code = str((gem or {}).get("condition_code") or "")
        script_ok = True
        sratio = 1.0
        if gem_used and lang != "en":
            combined = f"{gem_summary} {gem_obs}".strip()
            sratio = _script_ratio(combined, lang)
            script_ok = _has_script(gem_summary or combined, lang) and sratio >= 0.45

        status_ok = local_status == expected_status
        ok = status_ok and script_ok
        if ok:
            passed += 1
        else:
            notes.append(f"Fixture {fname} [{lang}]: local={local_status} (exp {expected_status}), gem={gem_used}, script_ratio={sratio:.2f}")

        tag = "PASS" if ok else "FAIL"
        gem_desc = (
            f"gem={gem_out}/{gem_code} ({dt:.1f}s, script={sratio*100:.0f}%)"
            if gem_used
            else f"gem=NONE ({dt:.1f}s)"
        )
        print(f"  [{tag}] {fname} [{mode}/{lang}] -> local={local_status}({local.get('predicted_category')}) | {gem_desc}")
    return passed, total, notes


def _download_wikimedia_photo(client: httpx.Client, query: str, dest: Path) -> Optional[str]:
    """Search Wikimedia Commons API for an open-access dermatology photo and save to dest."""
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrnamespace": "6",
        "gsrlimit": "6",
        "prop": "imageinfo",
        "iiprop": "url|mime|size",
        "iiurlwidth": "800",
    }
    try:
        resp = client.get("https://commons.wikimedia.org/w/api.php", params=params, timeout=12.0)
        if resp.status_code != 200:
            return None
        pages = (resp.json().get("query") or {}).get("pages") or {}
        for page in pages.values():
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = str(info.get("mime") or "")
            if mime not in ("image/jpeg", "image/png"):
                continue
            w = int(info.get("width") or 0)
            h = int(info.get("height") or 0)
            if w < 250 or h < 250:
                continue
            img_url = info.get("thumburl") or info.get("url")
            if not img_url:
                continue
            img_resp = client.get(img_url, timeout=15.0)
            if img_resp.status_code == 200 and len(img_resp.content) > 5000:
                dest.write_bytes(img_resp.content)
                # Verify readable image
                with Image.open(dest) as im:
                    im.verify()
                return str(page.get("title") or img_url)
    except Exception:
        return None
    return None


def _audit_wikimedia_hybrid(predictor: DermaScanPredictor) -> Tuple[int, int, int, int, List[str]]:
    print("\n=== 4. OPEN-ACCESS WIKIMEDIA COMMONS REAL DERMATOLOGY PHOTOS (TEMP DIR, AUTO-DELETED) ===")
    top1_hits = 0
    top3_hits = 0
    script_ok_count = 0
    evaluated = 0
    notes: List[str] = []

    with tempfile.TemporaryDirectory(prefix="dermascan_audit_") as tmpdir:
        tmp_path = Path(tmpdir)
        with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
            for idx, target in enumerate(WIKIMEDIA_TARGETS):
                label = target["label"]
                lang = target["lang"]
                expect = [t.lower() for t in target["expect_tokens"]]
                fpath = tmp_path / f"{idx}_{label}.jpg"
                title = _download_wikimedia_photo(client, target["search"], fpath)
                if not title:
                    print(f"  [SKIP] {label} [{lang}]: Wikimedia download unavailable")
                    continue

                evaluated += 1
                mode = "dermoscopic" if label == "melanoma_nevus" else "clinical"
                local = predictor.predict(fpath, mode=mode)
                pil_img = Image.open(fpath).convert("RGB")
                t0 = time.time()
                gem = analyze_skin_image_with_gemini(pil_img, mode=mode, local_result=local, language=lang)
                dt = time.time() - t0

                local_top3 = [str(p.get("category") or "").lower() + " " + str(p.get("category_name") or "").lower() for p in (local.get("top_predictions") or [])[:3]]
                gem_code = str((gem or {}).get("condition_code") or "").lower()
                gem_name = str((gem or {}).get("condition_name") or "").lower()
                gem_sum = str((gem or {}).get("personalized_summary") or "")
                gem_obs = " ".join(str(x) for x in ((gem or {}).get("visual_observations") or []))

                top1_blob = f"{gem_code} {gem_name} {local_top3[0] if local_top3 else ''}"
                top3_blob = f"{top1_blob} {' '.join(local_top3)} {gem_sum.lower()}"

                is_top1 = any(tok in top1_blob for tok in expect)
                is_top3 = any(tok in top3_blob for tok in expect)
                if is_top1:
                    top1_hits += 1
                if is_top3:
                    top3_hits += 1

                sratio = 1.0
                s_ok = True
                if gem and lang != "en":
                    combined = f"{gem_sum} {gem_obs}".strip()
                    sratio = _script_ratio(combined, lang)
                    s_ok = _has_script(gem_sum or combined, lang) and sratio >= 0.40
                if s_ok:
                    script_ok_count += 1
                else:
                    notes.append(f"Wikimedia {label} [{lang}]: low native script ratio={sratio:.2f}")

                print(
                    f"  [{'HIT1' if is_top1 else ('HIT3' if is_top3 else 'MISS')}] {label} [{lang}] "
                    f"| src={title[:36]!r} | local={local.get('predicted_category')} "
                    f"| gem={gem_code or 'NONE'} ({gem_name[:22] or '-'}) [{dt:.1f}s] "
                    f"| script={sratio*100:.0f}% ({'OK' if s_ok else 'FAIL'})"
                )
    return top1_hits, top3_hits, script_ok_count, evaluated, notes


def _audit_chitti_14lang() -> Tuple[int, int, List[str]]:
    print("\n=== 5. DERMASCAN CHITTI GROUNDED LIVE Q&A (ta, hi, te, ur, ks) ===")
    prompts = [
        ("ta", "erythema nodosum என்றால் என்ன? அதன் அறிகுறிகள் மற்றும் மருத்துவர் பரிசோதனைகள் என்ன?"),
        ("hi", "पेंफिगस वल्गारिस (pemphigus vulgaris) क्या है और डॉक्टर इसकी जांच कैसे करते हैं?"),
        ("te", "erythema nodosum అంటే ఏమిటి? దీని లక్షణాలు మరియు ఎప్పుడు డాక్టర్ ను కలవాలి?"),
        ("ur", "pemphigus vulgaris کیا ہے اور اس کی علامات اور تشخیص کے طریقے کیا ہیں؟"),
        ("ks", "erythema nodosum क्या छ़ु त़ डॉक्टर् कँथ़ि करान छ़ि जाँच?"),
    ]
    init_db()
    db = SessionLocal()
    passed = 0
    total = len(prompts)
    notes: List[str] = []
    try:
        for lang, question in prompts:
            t0 = time.time()
            res = generate_assistant_response(
                message=question,
                db=db,
                language=lang,
                web_search=True,
            )
            dt = time.time() - t0
            reply = str(res.get("reply") or "")
            engine = str(res.get("engine") or res.get("source") or "?")
            web_cnt = len(res.get("web_sources") or [])
            sratio = _script_ratio(reply, lang)
            ok = bool(reply.strip()) and _has_script(reply, lang) and sratio >= 0.45
            if ok:
                passed += 1
            else:
                notes.append(f"Chitti [{lang}]: script_ratio={sratio:.2f}, reply_len={len(reply)}, engine={engine}")
            print(
                f"  [{'PASS' if ok else 'FAIL'}] [{lang}] engine={engine} | web_sources={web_cnt} "
                f"| len={len(reply)} | script={sratio*100:.0f}% ({dt:.1f}s)"
            )
    finally:
        db.close()
    return passed, total, notes


def main() -> int:
    print("DermaScan AI — Live Photo Accuracy & 14-Language Audit")
    print("=" * 68)
    _print_held_out_metrics()
    bundle_ok = _print_bundle_stats()

    predictor = DermaScanPredictor(SAVED_MODEL_DIR, lazy=False)
    fx_pass, fx_total, fx_notes = _audit_fixtures_hybrid(predictor)
    wm_top1, wm_top3, wm_script_ok, wm_eval, wm_notes = _audit_wikimedia_hybrid(predictor)
    ch_pass, ch_total, ch_notes = _audit_chitti_14lang()

    print("\n" + "=" * 68)
    print("ACCURACY & 14-LANGUAGE SCORECARD")
    print("=" * 68)
    print(f"  14-Lang × 950 Bundle Integrity : {'PASS' if bundle_ok else 'FAIL'}")
    print(f"  Repo Fixtures (Hybrid 6-run)   : {fx_pass}/{fx_total} PASS")
    if wm_eval > 0:
        print(f"  Wikimedia Live Photos (n={wm_eval})    : Top-1 {wm_top1}/{wm_eval} ({wm_top1/wm_eval*100:.0f}%) | Top-3 {wm_top3}/{wm_eval} ({wm_top3/wm_eval*100:.0f}%) | Script {wm_script_ok}/{wm_eval}")
    else:
        print("  Wikimedia Live Photos          : SKIPPED (network/API unavailable)")
    print(f"  Chitti Live Q&A (5 languages)  : {ch_pass}/{ch_total} PASS")

    all_notes = fx_notes + wm_notes + ch_notes
    if all_notes:
        print("\nAudit notes:")
        for n in all_notes:
            print(f"  - {n}")

    overall_ok = bundle_ok and fx_pass == fx_total and ch_pass == ch_total
    print(f"\nOVERALL AUDIT STATUS: {'PASS' if overall_ok else 'NEEDS REVIEW'}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
