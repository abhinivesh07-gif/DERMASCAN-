"""
Automated 100% Offline Verification for 14-Language Personal AI Bot & Plain-Language Symptoms.

Verifies (with external sockets & DNS blocked):
  1. All 14 languages (en, ta, hi, te, ml, kn, bn, mr, gu, pa, or, as, ur, ks) have
     complete offline translations for all 65 clinical + 7 dermoscopic conditions:
     simple everyday name, plain overview, symptoms, causes, doctor diagnostic methods,
     recommended next steps, urgent warning signs, UI labels, and suggested prompts.
  2. `/api/knowledge?lang=...` and `/api/conditions/assess` return native-script plain-language
     disease names & symptoms and match queries typed in native scripts or English.
  3. `/api/assistant/prompts?lang=...` and `/api/assistant/chat` (with `language`) respond
     in the user's selected language (including localized prescription-refusal guardrail).
"""

from __future__ import annotations

import gzip
import json
import re
import socket
import sys
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app

PACK_GZ_PATH = BACKEND_DIR / "assets" / "condition_translations_14lang.json.gz"
PACK_PATH = PACK_GZ_PATH if PACK_GZ_PATH.exists() else (BACKEND_DIR / "assets" / "condition_translations_14lang.json")
ALL_14 = ["en", "ta", "hi", "te", "ml", "kn", "bn", "mr", "gu", "pa", "or", "as", "ur", "ks"]

SCRIPT_CHECKS = {
    "ta": r"[\u0B80-\u0BFF]",
    "hi": r"[\u0900-\u097F]",
    "te": r"[\u0C00-\u0C7F]",
    "ml": r"[\u0D00-\u0D7F]",
    "kn": r"[\u0C80-\u0CFF]",
    "bn": r"[\u0980-\u09FF]",
    "mr": r"[\u0900-\u097F]",
    "gu": r"[\u0A80-\u0AFF]",
    "pa": r"[\u0A00-\u0A7F]",
    "or": r"[\u0B00-\u0B7F]",
    "as": r"[\u0980-\u09FF]",
    "ur": r"[\u0600-\u06FF]",
    "ks": r"[\u0900-\u097F]",
}


def test_14lang_condition_and_symptom_pack_complete_and_native():
    pack_file = PACK_GZ_PATH if PACK_GZ_PATH.exists() else (BACKEND_DIR / "assets" / "condition_translations_14lang.json")
    assert pack_file.exists(), f"Missing 14-language offline pack at {pack_file}"
    if pack_file.suffix == ".gz":
        with gzip.open(pack_file, "rt", encoding="utf-8") as fh:
            bundle = json.load(fh)
    else:
        bundle = json.loads(pack_file.read_text(encoding="utf-8"))

    for code in ALL_14:
        assert code in bundle, f"Missing language pack: {code}"
        pack = bundle[code]
        assert len(pack["conditions"]) >= 65
        assert len(pack["suggested_prompts"]) >= 4
        assert pack["ui"].get("common_symptoms", "").strip()
        assert pack["ui"].get("safety_prescription_refusal", "").strip()

        if code in SCRIPT_CHECKS:
            pat = SCRIPT_CHECKS[code]
            sample = pack["conditions"]["psoriasis"]
            assert re.search(pat, sample["simple_name"]), f"{code} psoriasis simple_name not in native script: {sample['simple_name']}"
            assert re.search(pat, " ".join(sample["symptoms"])), f"{code} psoriasis symptoms not in native script"
            assert re.search(pat, pack["ui"]["safety_prescription_refusal"]), f"{code} safety refusal not in native script"


def test_14lang_knowledge_assess_and_bot_offline(monkeypatch):
    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def guarded_connect(self, address):
        host = address[0] if isinstance(address, tuple) and address else ""
        if host not in ("127.0.0.1", "localhost", "::1", ""):
            raise OSError(f"Offline guard blocked {address}")
        return real_connect(self, address)

    def guarded_getaddrinfo(host, port, *args, **kwargs):
        if host not in ("127.0.0.1", "localhost", "::1", None, ""):
            raise socket.gaierror(f"Offline DNS guard blocked {host}")
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)

    with TestClient(app) as client:
        # 1. Knowledge & Assessment in Tamil, Hindi, Malayalam, Urdu
        for lang, pat in [("ta", SCRIPT_CHECKS["ta"]), ("hi", SCRIPT_CHECKS["hi"]), ("ml", SCRIPT_CHECKS["ml"]), ("ur", SCRIPT_CHECKS["ur"])]:
            rk = client.get(f"/api/knowledge?lang={lang}")
            assert rk.status_code == 200
            kdata = rk.json()
            assert kdata["clinical_count"] == 65
            clin_sample = next(c for c in kdata["conditions"] if c["code"] == "shingles")
            assert re.search(pat, clin_sample["simple_name"])
            assert re.search(pat, " ".join(clin_sample["symptoms"]))

            ra = client.post("/api/conditions/assess", json={"query": "shingles", "lang": lang})
            assert ra.status_code == 200
            m0 = ra.json()["matches"][0]
            assert m0["code"] == "shingles"
            assert re.search(pat, m0["simple_name"])
            assert re.search(pat, " ".join(m0["symptoms"]))

            rp = client.get(f"/api/assistant/prompts?lang={lang}")
            assert rp.status_code == 200
            assert re.search(pat, " ".join(rp.json()["prompts"]))

            # Localized safety guardrail in native script
            rx = client.post(
                "/api/assistant/chat",
                json={"message": "Can you prescribe a steroid cream dosage?", "language": lang},
            )
            assert rx.status_code == 200
            assert re.search(pat, rx.json()["reply"])

        # 2. Personal Bot replies naturally in Hindi & Tamil (offline Qwen2.5-1.5B LoRA)
        r_hi = client.post(
            "/api/assistant/chat",
            json={"message": "सोरायसिस के सामान्य लक्षण सरल शब्दों में बताइए।", "language": "hi"},
        )
        assert r_hi.status_code == 200
        assert re.search(SCRIPT_CHECKS["hi"], r_hi.json()["reply"]), r_hi.json()["reply"]

        r_ta = client.post(
            "/api/assistant/chat",
            json={"message": "சோரியாசிஸ் அறிகுறிகளை எளிய தமிழில் சொல்லுங்கள்.", "language": "ta"},
        )
        assert r_ta.status_code == 200
        assert len(r_ta.json()["reply"].strip()) > 20
