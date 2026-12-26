"""
Expanded Skin Disease Encyclopedia Service (600-1,000+ Conditions).

Provides:
  - Fast, thread-safe in-memory catalog backed by `backend/assets/skin_disease_catalog.json.gz`
    (with graceful zero-crash fallback to DermaScan's 100 core conditions).
  - Idempotent SQLite / PostgreSQL seeding into `skin_conditions`.
  - Ranked multi-field search with clinical group aliases and pagination.
  - Exact / slug / synonym / ICD-10-CM / token condition resolution.
  - On-demand 24h TTL live medical auto-refresh via `web_search_service.search_live_web`
    (gracefully offline during pytest unless mocked).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import gzip
import json
import logging
from pathlib import Path
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
CATALOG_GZ_PATH = BACKEND_DIR / "assets" / "skin_disease_catalog.json.gz"
CATALOG_JSON_PATH = BACKEND_DIR / "assets" / "skin_disease_catalog.json"

_CATALOG_LOCK = threading.RLock()
_CATALOG_STATE: Optional[Dict[str, Any]] = None
_IN_FALLBACK_LOAD = threading.local()

_TIER_ORDER: Dict[str, int] = {
    "dermoscopic": 0,
    "clinical": 1,
    "reference": 2,
    "catalog": 3,
}

_URGENCY_ORDER: Dict[str, int] = {
    "emergency": 0,
    "high": 1,
    "moderate": 2,
    "routine": 3,
}

_KNOWN_GROUPS = {
    "malignant",
    "inflammatory",
    "fungal",
    "bacterial",
    "viral",
    "parasitic",
    "autoimmune",
    "bullous",
    "pigment",
    "hair_nail",
    "benign_growth",
    "vascular",
    "genetic",
    "other",
}

_GROUP_ALIASES: Dict[str, set[str]] = {
    "infection": {"fungal", "bacterial", "viral", "parasitic"},
    "infectious": {"fungal", "bacterial", "viral", "parasitic"},
    "pigment_hair": {"pigment", "hair_nail", "benign_growth", "vascular"},
    "pigment_and_hair": {"pigment", "hair_nail", "benign_growth", "vascular"},
    "autoimmune": {"autoimmune", "bullous"},
    "autoimmune_bullous": {"autoimmune", "bullous"},
}

_STOP_TOKENS = {
    "the", "and", "for", "with", "from", "that", "this", "skin", "disease",
    "condition", "disorder", "syndrome", "unspecified", "other", "of", "in",
    "to", "or", "on", "at", "by", "type", "like", "due", "not",
}

_PROFILE_KEYS = (
    "symptoms",
    "possible_causes",
    "diagnostic_methods_used_by_doctors",
    "differential_diagnoses",
    "common_body_sites",
    "contagious_status",
    "self_care_and_prevention",
    "when_to_seek_urgent_care",
    "triage_note",
    "source_dataset",
    "source_urls",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso_dt(raw: Any) -> Optional[datetime]:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    text = str(raw).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _slugify_code(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", (raw or "").strip().lower()).strip("_")
    return cleaned[:60]


def _normalize_text(raw: str) -> str:
    cleaned = re.sub(r"\([^)]*\)", " ", (raw or "").lower())
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned).strip()
    return re.sub(r"\s+", " ", cleaned)


def _normalize_icd10(raw: str) -> str:
    return re.sub(r"[^A-Z0-9.]", "", (raw or "").strip().upper())


def _safe_str_list(val: Any) -> List[str]:
    if not val:
        return []
    if isinstance(val, str):
        text = val.strip()
        return [text] if text else []
    if isinstance(val, (list, tuple)):
        out: List[str] = []
        seen: set[str] = set()
        for item in val:
            s = str(item or "").strip()
            if s and s.lower() not in seen:
                seen.add(s.lower())
                out.append(s)
        return out
    return []


def _safe_sources_list(val: Any) -> List[Dict[str, str]]:
    if not isinstance(val, list):
        return []
    out: List[Dict[str, str]] = []
    for item in val:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        if not url and not title:
            continue
        out.append(
            {
                "title": title[:180],
                "url": url,
                "source": str(item.get("source") or "Web")[:80],
                "published": str(item.get("published") or "")[:40],
                "snippet": str(item.get("snippet") or "")[:420],
            }
        )
    return out


def _normalize_group_bucket(raw_group: str) -> str:
    g = (raw_group or "").strip().lower()
    if g in _KNOWN_GROUPS:
        return g
    if any(k in g for k in ("malignant", "melanoma", "carcinoma", "pre-malignant", "cancer", "sarcoma", "lymphoma")):
        return "malignant"
    if any(k in g for k in ("fungal", "tinea", "yeast", "candida", "dermatophyte", "mycosis")):
        return "fungal"
    if any(k in g for k in ("bacterial", "pyoderma", "impetigo", "cellulitis", "staph", "strep")):
        return "bacterial"
    if any(k in g for k in ("viral", "herpes", "hpv", "wart", "pox", "molluscum", "zoster")):
        return "viral"
    if any(k in g for k in ("parasit", "scabies", "mite", "lice", "pedicul", "infest", "bite")):
        return "parasitic"
    if any(k in g for k in ("bullous", "blister", "pemphig")):
        return "bullous"
    if any(k in g for k in ("autoimmune", "lupus", "connective", "sclero", "dermatomyositis")):
        return "autoimmune"
    if any(k in g for k in ("pigment", "melasma", "vitiligo", "lentig", "dyschrom")):
        return "pigment"
    if any(k in g for k in ("hair", "nail", "alopecia", "onycho", "follicul")):
        return "hair_nail"
    if any(k in g for k in ("vascular", "hemangioma", "angioma", "purpura", "vessel", "stasis", "cold-sensitive")):
        return "vascular"
    if any(k in g for k in ("genetic", "congenital", "hereditary", "ichthyos", "keratoderma")):
        return "genetic"
    if any(k in g for k in ("benign", "fibrous", "keratosis", "nevus", "cyst", "lipoma", "adnexal", "normal skin")):
        return "benign_growth"
    if any(
        k in g
        for k in (
            "inflamm", "dermatitis", "eczema", "psoriasis", "acne", "rosacea",
            "urticaria", "lichen", "pilosebaceous", "friction", "photosensit", "prurit",
        )
    ):
        return "inflammatory"
    return "other"


def _normalize_condition_dict(raw: Dict[str, Any], default_updated: str) -> Optional[Dict[str, Any]]:
    code = str(raw.get("code") or "").strip().lower()
    if not code:
        return None
    name = str(raw.get("name") or code.replace("_", " ").title()).strip()
    short_name = str(raw.get("short_name") or name).strip()[:120]
    tier = str(raw.get("tier") or "catalog").strip().lower()
    if tier not in _TIER_ORDER:
        tier = "catalog"
    clinical_group = str(raw.get("clinical_group") or "other").strip() or "other"
    urgency = str(raw.get("urgency") or "routine").strip().lower()
    if urgency not in _URGENCY_ORDER:
        urgency = "routine"
    risk_level = str(raw.get("risk_level") or "").strip().lower()
    if risk_level not in {"high", "standard"}:
        risk_level = (
            "high"
            if (urgency in {"emergency", "high"} or _normalize_group_bucket(clinical_group) == "malignant")
            else "standard"
        )

    icd10_codes = [_normalize_icd10(x) for x in _safe_str_list(raw.get("icd10_codes")) if _normalize_icd10(x)]
    synonyms = _safe_str_list(raw.get("synonyms"))
    last_refresh_dt = _parse_iso_dt(raw.get("last_live_refresh_at"))

    return {
        "code": code[:64],
        "name": name[:180],
        "short_name": short_name,
        "tier": tier,
        "clinical_group": clinical_group[:64],
        "urgency": urgency,
        "risk_level": risk_level,
        "icd10_codes": icd10_codes,
        "synonyms": synonyms,
        "description": str(raw.get("description") or "").strip(),
        "symptoms": _safe_str_list(raw.get("symptoms")),
        "possible_causes": _safe_str_list(raw.get("possible_causes")),
        "diagnostic_methods_used_by_doctors": _safe_str_list(raw.get("diagnostic_methods_used_by_doctors")),
        "differential_diagnoses": _safe_str_list(raw.get("differential_diagnoses")),
        "common_body_sites": str(raw.get("common_body_sites") or "").strip(),
        "contagious_status": str(raw.get("contagious_status") or "").strip(),
        "self_care_and_prevention": _safe_str_list(raw.get("self_care_and_prevention")),
        "when_to_seek_urgent_care": _safe_str_list(raw.get("when_to_seek_urgent_care")),
        "triage_note": str(raw.get("triage_note") or "").strip(),
        "source_dataset": str(raw.get("source_dataset") or "DermaScan Core Clinical").strip(),
        "source_urls": _safe_str_list(raw.get("source_urls")),
        "live_update_summary": (str(raw["live_update_summary"]).strip() if raw.get("live_update_summary") else None),
        "live_sources": _safe_sources_list(raw.get("live_sources")),
        "last_live_refresh_at": last_refresh_dt.isoformat() if last_refresh_dt else None,
        "last_updated": str(raw.get("last_updated") or default_updated).strip(),
    }


def _copy_condition(entry: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(entry)
    for k in (
        "icd10_codes",
        "synonyms",
        "symptoms",
        "possible_causes",
        "diagnostic_methods_used_by_doctors",
        "differential_diagnoses",
        "self_care_and_prevention",
        "when_to_seek_urgent_care",
        "source_urls",
    ):
        out[k] = list(entry.get(k) or [])
    out["live_sources"] = [dict(s) for s in (entry.get("live_sources") or [])]
    return out


def _build_core_fallback_envelope() -> Dict[str, Any]:
    """Graceful fallback to DermaScan's 100 built-in core conditions when seed .json.gz is absent."""
    now_iso = _utc_now_iso()
    conditions: List[Dict[str, Any]] = []

    _IN_FALLBACK_LOAD.active = True
    try:
        from ml.categories import CATEGORY_INFO, HAM10000_CLASSES
        from ml.clinical_categories import CLINICAL_CATEGORY_INFO, CLINICAL_CLASSES
        from ml.condition_diagnosis_profiles import (
            EXTENDED_REFERENCE_CONDITIONS,
            get_condition_diagnosis_profile,
        )

        for code in HAM10000_CLASSES:
            c = CATEGORY_INFO[code]
            prof = get_condition_diagnosis_profile(code, c)
            urgency = "high" if code in {"mel", "bcc", "akiec"} else "routine"
            conditions.append(
                {
                    "code": code,
                    "name": c["name"],
                    "short_name": c["short_name"],
                    "tier": "dermoscopic",
                    "clinical_group": _normalize_group_bucket(c.get("clinical_group", "")),
                    "urgency": urgency,
                    "risk_level": "high" if code in {"mel", "bcc", "akiec"} else "standard",
                    "icd10_codes": [],
                    "synonyms": [c["short_name"]],
                    "description": c.get("description", ""),
                    "symptoms": [],
                    "possible_causes": prof.get("possible_causes", []),
                    "diagnostic_methods_used_by_doctors": prof.get("diagnostic_methods_used_by_doctors", []),
                    "differential_diagnoses": prof.get("differential_diagnoses", []),
                    "common_body_sites": prof.get("common_body_sites", ""),
                    "contagious_status": prof.get("contagious_status", ""),
                    "self_care_and_prevention": prof.get("self_care_and_prevention", []),
                    "when_to_seek_urgent_care": prof.get("when_to_seek_urgent_care", []),
                    "triage_note": c.get("triage_note", ""),
                    "source_dataset": "HAM10000 (Harvard Dataverse, CC BY-NC 4.0)",
                    "source_urls": [],
                    "last_updated": now_iso,
                }
            )

        for code in CLINICAL_CLASSES:
            c = CLINICAL_CATEGORY_INFO[code]
            prof = get_condition_diagnosis_profile(code, c)
            urgency = c.get("urgency", "routine")
            conditions.append(
                {
                    "code": code,
                    "name": c["name"],
                    "short_name": c["short_name"],
                    "tier": "clinical",
                    "clinical_group": _normalize_group_bucket(c.get("clinical_group", "")),
                    "urgency": urgency,
                    "risk_level": "high" if urgency in {"emergency", "high"} else "standard",
                    "icd10_codes": [],
                    "synonyms": [c["short_name"]],
                    "description": c.get("description", ""),
                    "symptoms": c.get("symptoms", []),
                    "possible_causes": prof.get("possible_causes", []),
                    "diagnostic_methods_used_by_doctors": prof.get("diagnostic_methods_used_by_doctors", []),
                    "differential_diagnoses": prof.get("differential_diagnoses", []),
                    "common_body_sites": prof.get("common_body_sites", ""),
                    "contagious_status": prof.get("contagious_status", ""),
                    "self_care_and_prevention": prof.get("self_care_and_prevention", []),
                    "when_to_seek_urgent_care": prof.get("when_to_seek_urgent_care", []),
                    "triage_note": c.get("triage_note", ""),
                    "source_dataset": c.get("source_dataset", "DermaScan Core Clinical"),
                    "source_urls": [],
                    "last_updated": now_iso,
                }
            )

        for code, ref in EXTENDED_REFERENCE_CONDITIONS.items():
            urgency = ref.get("urgency", "routine")
            conditions.append(
                {
                    "code": code,
                    "name": ref["name"],
                    "short_name": ref["short_name"],
                    "tier": "reference",
                    "clinical_group": _normalize_group_bucket(ref.get("clinical_group", "")),
                    "urgency": urgency,
                    "risk_level": "high" if urgency in {"emergency", "high"} else "standard",
                    "icd10_codes": [],
                    "synonyms": [ref["short_name"]],
                    "description": ref.get("description", ""),
                    "symptoms": ref.get("symptoms", []),
                    "possible_causes": ref.get("possible_causes", []),
                    "diagnostic_methods_used_by_doctors": ref.get("diagnostic_methods_used_by_doctors", []),
                    "differential_diagnoses": ref.get("differential_diagnoses", []),
                    "common_body_sites": ref.get("common_body_sites", ""),
                    "contagious_status": ref.get("contagious_status", ""),
                    "self_care_and_prevention": ref.get("self_care_and_prevention", []),
                    "when_to_seek_urgent_care": ref.get("when_to_seek_urgent_care", []),
                    "triage_note": ref.get("triage_note", ""),
                    "source_dataset": ref.get("source_dataset", "DermaScan Clinical Reference"),
                    "source_urls": [],
                    "last_updated": now_iso,
                }
            )
    finally:
        _IN_FALLBACK_LOAD.active = False

    return {
        "version": "1.0.0-core-fallback",
        "generated_at": now_iso,
        "sources": ["DermaScan Core Clinical"],
        "count": len(conditions),
        "conditions": conditions,
    }


def _read_seed_envelope() -> Dict[str, Any]:
    if CATALOG_GZ_PATH.is_file():
        try:
            with gzip.open(CATALOG_GZ_PATH, "rt", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and isinstance(data.get("conditions"), list) and data["conditions"]:
                return data
        except Exception as exc:
            logger.warning("Failed reading %s (%s); falling back.", CATALOG_GZ_PATH, exc)
    if CATALOG_JSON_PATH.is_file():
        try:
            data = json.loads(CATALOG_JSON_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("conditions"), list) and data["conditions"]:
                return data
        except Exception as exc:
            logger.warning("Failed reading %s (%s); falling back.", CATALOG_JSON_PATH, exc)
    return _build_core_fallback_envelope()


def _tokenize(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 2 and t not in _STOP_TOKENS]


def _build_state(envelope: Dict[str, Any]) -> Dict[str, Any]:
    version = str(envelope.get("version") or "2.0.0")
    generated_at = str(envelope.get("generated_at") or _utc_now_iso())
    sources = _safe_str_list(envelope.get("sources")) or ["DermaScan Core Clinical"]

    items: List[Dict[str, Any]] = []
    by_code: Dict[str, Dict[str, Any]] = {}
    by_name: Dict[str, List[str]] = {}
    by_icd10: Dict[str, List[str]] = {}
    search_docs: Dict[str, Dict[str, Any]] = {}
    by_tier: Dict[str, int] = {}
    by_group: Dict[str, int] = {}

    for raw in envelope.get("conditions") or []:
        if not isinstance(raw, dict):
            continue
        item = _normalize_condition_dict(raw, default_updated=generated_at)
        if not item:
            continue
        code = item["code"]
        if code in by_code:
            continue

        items.append(item)
        by_code[code] = item

        tier = item["tier"]
        bucket = _normalize_group_bucket(item["clinical_group"])
        by_tier[tier] = by_tier.get(tier, 0) + 1
        by_group[bucket] = by_group.get(bucket, 0) + 1

        # Name / synonym index
        candidate_names = [item["name"], item["short_name"], *item["synonyms"]]
        seen_norms: set[str] = set()
        for nm in candidate_names:
            for key in (nm.strip().lower(), _normalize_text(nm)):
                if key and key not in seen_norms:
                    seen_norms.add(key)
                    by_name.setdefault(key, []).append(code)

        # ICD-10 index
        for icd in item["icd10_codes"]:
            by_icd10.setdefault(icd, []).append(code)
            base_icd = icd.split(".", 1)[0]
            if base_icd and base_icd != icd:
                by_icd10.setdefault(base_icd, []).append(code)

        syns_text = " ".join(item["synonyms"]).lower()
        icd_text = " ".join(item["icd10_codes"]).lower()
        sym_text = " ".join(item["symptoms"]).lower()
        diff_text = " ".join(item["differential_diagnoses"]).lower()
        name_low = item["name"].lower()
        short_low = item["short_name"].lower()
        desc_low = item["description"].lower()
        grp_low = item["clinical_group"].lower()
        name_tokens = set(_tokenize(f"{name_low} {short_low} {syns_text}"))

        search_docs[code] = {
            "code": code,
            "code_space": code.replace("_", " "),
            "name": name_low,
            "name_norm": _normalize_text(name_low),
            "short": short_low,
            "syns": syns_text,
            "icd": icd_text,
            "icd_upper": [x.upper() for x in item["icd10_codes"]],
            "desc": desc_low,
            "syms": sym_text,
            "grp": grp_low,
            "bucket": bucket,
            "diff": diff_text,
            "name_tokens": name_tokens,
            "tier_rank": _TIER_ORDER.get(tier, 9),
            "urgency_rank": _URGENCY_ORDER.get(item["urgency"], 9),
        }

    # Deterministic default order: core tiers first, then urgency, then alphabetical
    items.sort(
        key=lambda it: (
            _TIER_ORDER.get(it["tier"], 9),
            _URGENCY_ORDER.get(it["urgency"], 9),
            it["name"].lower(),
        )
    )

    stats = {
        "total_conditions": len(items),
        "by_tier": dict(sorted(by_tier.items(), key=lambda kv: _TIER_ORDER.get(kv[0], 9))),
        "by_group": dict(sorted(by_group.items(), key=lambda kv: (-kv[1], kv[0]))),
        "generated_at": generated_at,
        "catalog_version": version,
        "sources": sources,
    }

    return {
        "version": version,
        "generated_at": generated_at,
        "sources": sources,
        "items": items,
        "by_code": by_code,
        "by_name": by_name,
        "by_icd10": by_icd10,
        "search_docs": search_docs,
        "stats": stats,
        "groups": list(stats["by_group"].keys()),
        "tiers": list(stats["by_tier"].keys()),
    }


def _get_state() -> Optional[Dict[str, Any]]:
    global _CATALOG_STATE
    if getattr(_IN_FALLBACK_LOAD, "active", False):
        return None
    if _CATALOG_STATE is not None:
        return _CATALOG_STATE
    with _CATALOG_LOCK:
        if getattr(_IN_FALLBACK_LOAD, "active", False):
            return None
        if _CATALOG_STATE is None:
            _CATALOG_STATE = _build_state(_read_seed_envelope())
        return _CATALOG_STATE


def reload_catalog() -> Dict[str, Any]:
    """Force-reload the gzipped seed catalog into the thread-safe singleton cache."""
    global _CATALOG_STATE
    with _CATALOG_LOCK:
        _CATALOG_STATE = _build_state(_read_seed_envelope())
        return dict(_CATALOG_STATE["stats"])


def get_catalog_stats() -> Dict[str, Any]:
    """Return summary counts, tiers, groups, catalog version, and source metadata."""
    state = _get_state()
    if state is None:
        return {
            "total_conditions": 0,
            "by_tier": {},
            "by_group": {},
            "generated_at": _utc_now_iso(),
            "catalog_version": "loading",
            "sources": [],
        }
    return {
        "total_conditions": state["stats"]["total_conditions"],
        "by_tier": dict(state["stats"]["by_tier"]),
        "by_group": dict(state["stats"]["by_group"]),
        "generated_at": state["stats"]["generated_at"],
        "catalog_version": state["stats"]["catalog_version"],
        "sources": list(state["stats"]["sources"]),
    }


def get_condition_by_code(code: str) -> Optional[Dict[str, Any]]:
    """Return a copy of the normalized condition monograph for an exact code (case-insensitive)."""
    if not code:
        return None
    state = _get_state()
    if state is None:
        return None
    entry = state["by_code"].get(code.strip().lower())
    return _copy_condition(entry) if entry else None


def resolve_condition(code_or_name: str, icd10_hint: str = "") -> Optional[Dict[str, Any]]:
    """
    Resolve an arbitrary condition code, medical name, synonym, or ICD-10-CM hint
    to a canonical catalog entry using ordered confidence stages:
      1. Exact code
      2. Slugified code
      3. Exact / normalized name or synonym
      4. ICD-10-CM exact or prefix match
      5. High-confidence token match
    """
    state = _get_state()
    if state is None:
        return None

    raw = (code_or_name or "").strip()
    by_code: Dict[str, Dict[str, Any]] = state["by_code"]
    by_name: Dict[str, List[str]] = state["by_name"]
    by_icd10: Dict[str, List[str]] = state["by_icd10"]

    if raw:
        # 1. Exact code
        exact = by_code.get(raw.lower())
        if exact:
            return _copy_condition(exact)

        # 2. Slugified code
        slug = _slugify_code(raw)
        if slug and slug in by_code:
            return _copy_condition(by_code[slug])

        # 3. Exact or normalized name / synonym
        for key in (raw.lower(), _normalize_text(raw)):
            if key and key in by_name:
                candidates = by_name[key]
                best = min(candidates, key=lambda c: _TIER_ORDER.get(by_code[c]["tier"], 9))
                return _copy_condition(by_code[best])

    # 4. ICD-10-CM exact / prefix match
    norm_icd = _normalize_icd10(icd10_hint)
    if norm_icd:
        if norm_icd in by_icd10:
            cands = by_icd10[norm_icd]
            best = min(cands, key=lambda c: _TIER_ORDER.get(by_code[c]["tier"], 9))
            return _copy_condition(by_code[best])
        base_icd = norm_icd.split(".", 1)[0]
        if base_icd in by_icd10:
            cands = by_icd10[base_icd]
            best = min(cands, key=lambda c: _TIER_ORDER.get(by_code[c]["tier"], 9))
            return _copy_condition(by_code[best])
        if len(base_icd) >= 3:
            prefix_hits: List[Tuple[int, int, str]] = []
            for icd_key, cands in by_icd10.items():
                if icd_key.startswith(base_icd) or base_icd.startswith(icd_key):
                    if len(icd_key) >= 3:
                        for c in cands:
                            prefix_hits.append((-len(icd_key), _TIER_ORDER.get(by_code[c]["tier"], 9), c))
            if prefix_hits:
                prefix_hits.sort()
                return _copy_condition(by_code[prefix_hits[0][2]])

    # 5. High-confidence token match
    if raw:
        q_tokens = set(_tokenize(raw))
        if q_tokens:
            best_score = 0.0
            best_code: Optional[str] = None
            for code, doc in state["search_docs"].items():
                n_toks = doc["name_tokens"]
                if not n_toks:
                    continue
                overlap = len(q_tokens & n_toks)
                if overlap == 0:
                    continue
                # Require either all query tokens matched (>= 2) or very high Jaccard similarity
                coverage = overlap / len(q_tokens)
                jaccard = overlap / len(q_tokens | n_toks)
                if len(q_tokens) == 1:
                    if jaccard < 0.5:
                        continue
                elif coverage < 0.65 and jaccard < 0.5:
                    continue
                score = jaccard * 60.0 + coverage * 40.0 + (4.0 - doc["tier_rank"]) * 0.5
                if score > best_score:
                    best_score = score
                    best_code = code
            if best_code and best_score >= 58.0:
                return _copy_condition(by_code[best_code])

    return None


def _matches_group_filter(item: Dict[str, Any], bucket: str, group_filter: str) -> bool:
    gf = (group_filter or "all").strip().lower()
    if not gf or gf == "all":
        return True
    if gf in {"high_risk", "high-risk", "urgent"}:
        return (
            item["risk_level"] == "high"
            or item["urgency"] in {"emergency", "high"}
            or bucket == "malignant"
        )
    if gf in _GROUP_ALIASES:
        return bucket in _GROUP_ALIASES[gf]
    if bucket == gf:
        return True
    return gf in item["clinical_group"].lower()


def search_conditions(
    q: str = "",
    group: str = "all",
    tier: str = "all",
    urgency: str = "all",
    limit: int = 30,
    offset: int = 0,
    lang: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Search and filter the full skin disease catalog with ranked relevance scoring,
    including native-script search across all 14 supported languages.
    """
    state = _get_state()
    if state is None:
        return {
            "total": 0,
            "count": 0,
            "offset": 0,
            "limit": limit,
            "items": [],
            "groups": [],
            "tiers": [],
            "catalog_version": "loading",
            "generated_at": _utc_now_iso(),
        }

    safe_limit = max(1, min(int(limit or 30), 200))
    safe_offset = max(0, int(offset or 0))
    tier_f = (tier or "all").strip().lower()
    urg_f = (urgency or "all").strip().lower()
    q_clean = (q or "").strip()
    q_low = q_clean.lower()
    q_norm = _normalize_text(q_clean)
    q_upper = _normalize_icd10(q_clean)
    q_tokens = _tokenize(q_clean)

    localized_boost: Dict[str, float] = {}
    if q_clean and any(ord(ch) > 127 for ch in q_clean):
        try:
            from ml.condition_translations import find_condition_codes_by_localized_text

            loc_codes = find_condition_codes_by_localized_text(q_clean, lang=lang, max_results=50)
            for rank, lc_code in enumerate(loc_codes):
                code_l = str(lc_code or "").strip().lower()
                if code_l and code_l not in localized_boost:
                    localized_boost[code_l] = max(110.0, 230.0 - rank * 2.0)
        except Exception:
            pass

    search_docs = state["search_docs"]
    matched: List[Tuple[float, Dict[str, Any]]] = []

    for item in state["items"]:
        code = item["code"]
        doc = search_docs[code]

        if tier_f and tier_f != "all" and item["tier"] != tier_f:
            continue
        if urg_f and urg_f != "all" and item["urgency"] != urg_f:
            continue
        if not _matches_group_filter(item, doc["bucket"], group):
            continue

        if not q_low:
            matched.append((0.0, item))
            continue

        score = localized_boost.get(code, 0.0)
        # Exact high-signal matches
        if q_low == code or q_low == doc["name"] or q_low == doc["short"] or (q_norm and q_norm == doc["name_norm"]):
            score += 220.0
        elif q_upper and len(q_upper) >= 2 and any(x == q_upper for x in doc["icd_upper"]):
            score += 210.0
        elif doc["name"].startswith(q_low) or doc["short"].startswith(q_low) or code.startswith(q_low):
            score += 145.0
        elif q_upper and len(q_upper) >= 2 and any(x.startswith(q_upper) for x in doc["icd_upper"]):
            score += 130.0
        elif q_low in doc["name"] or q_low in doc["short"] or (q_norm and q_norm in doc["name_norm"]):
            score += 95.0
        elif q_low in doc["syns"]:
            score += 88.0
        elif q_low in doc["code_space"] or q_low in doc["icd"]:
            score += 78.0

        # Secondary full-text substring match
        if q_low in doc["syms"]:
            score += 42.0
        if q_low in doc["diff"]:
            score += 32.0
        if q_low in doc["grp"]:
            score += 28.0
        if q_low in doc["desc"]:
            score += 24.0

        # Token-level scoring
        if q_tokens:
            hits = 0
            for tok in q_tokens:
                matched_tok = False
                if tok in doc["name"] or tok in doc["short"]:
                    score += 24.0
                    matched_tok = True
                elif tok in doc["syns"]:
                    score += 18.0
                    matched_tok = True
                if tok in doc["icd"] or tok in doc["code_space"]:
                    score += 14.0
                    matched_tok = True
                if tok in doc["syms"]:
                    score += 10.0
                    matched_tok = True
                if tok in doc["grp"]:
                    score += 8.0
                    matched_tok = True
                if tok in doc["diff"]:
                    score += 7.0
                    matched_tok = True
                if tok in doc["desc"]:
                    score += 5.0
                    matched_tok = True
                if matched_tok:
                    hits += 1
            if hits == len(q_tokens) and len(q_tokens) >= 2:
                score += 20.0

        if score > 0:
            # Tiny tier preference so trained core conditions edge out identical catalog entries
            score += max(0, 4 - doc["tier_rank"]) * 1.5
            matched.append((score, item))

    if q_low:
        matched.sort(key=lambda pair: (-pair[0], search_docs[pair[1]["code"]]["tier_rank"], pair[1]["name"].lower()))

    total = len(matched)
    page_items = [_copy_condition(it) for _, it in matched[safe_offset : safe_offset + safe_limit]]
    return {
        "total": total,
        "count": len(page_items),
        "offset": safe_offset,
        "limit": safe_limit,
        "items": page_items,
        "groups": list(state["groups"]),
        "tiers": list(state["tiers"]),
        "catalog_version": state["version"],
        "generated_at": state["generated_at"],
    }


def is_condition_live_stale(condition: Dict[str, Any]) -> bool:
    """Return True when a condition has never been live-refreshed or exceeds the configured TTL."""
    refreshed_dt = _parse_iso_dt(condition.get("last_live_refresh_at"))
    if refreshed_dt is None:
        return True
    ttl_hours = max(0, int(settings.DISEASE_LIVE_REFRESH_TTL_HOURS))
    return (datetime.now(timezone.utc) - refreshed_dt) >= timedelta(hours=ttl_hours)


def _fetch_live_condition_updates(name: str, icd10_codes: List[str]) -> List[Dict[str, str]]:
    """Query sanctioned live medical web sources via `web_search_service.search_live_web`."""
    if not settings.ENABLE_WEB_SEARCH:
        return []
    try:
        from app.services import web_search_service

        primary_query = f"{name} dermatology guidelines treatment diagnosis"
        payload = web_search_service.search_live_web(primary_query, is_medical=True, max_results=5)
        raw_results = (payload or {}).get("results") or []
        if not raw_results:
            fallback_query = f"{name} skin condition"
            payload = web_search_service.search_live_web(fallback_query, is_medical=True, max_results=5)
            raw_results = (payload or {}).get("results") or []
        return _safe_sources_list(raw_results)
    except Exception as exc:
        logger.warning("Live condition refresh failed for '%s': %s", name, exc)
        return []


def _summarize_live_sources(name: str, sources: List[Dict[str, str]]) -> str:
    if not sources:
        return ""
    lines = [f"Latest live medical references retrieved for {name}:"]
    for item in sources[:4]:
        title = item.get("title") or "Medical Reference"
        src = item.get("source") or "Web"
        pub = f", {item['published']}" if item.get("published") else ""
        snippet = (item.get("snippet") or "").strip()
        if snippet:
            lines.append(f"- {title} ({src}{pub}): {snippet[:220]}")
        else:
            lines.append(f"- {title} ({src}{pub})")
    return "\n".join(lines)


def _build_profile_json(entry: Dict[str, Any]) -> str:
    profile = {k: entry.get(k) for k in _PROFILE_KEYS}
    return json.dumps(profile, ensure_ascii=False)


def _apply_live_fields_to_cache(
    code: str,
    summary: Optional[str],
    sources: List[Dict[str, str]],
    last_refresh_iso: Optional[str],
    updated_iso: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    state = _get_state()
    if state is None:
        return None
    key = code.strip().lower()
    with _CATALOG_LOCK:
        target = state["by_code"].get(key)
        if not target:
            return None
        if summary is not None:
            target["live_update_summary"] = summary
        if sources is not None:
            target["live_sources"] = [dict(s) for s in sources]
        if last_refresh_iso is not None:
            target["last_live_refresh_at"] = last_refresh_iso
        if updated_iso is not None:
            target["last_updated"] = updated_iso
        return _copy_condition(target)


def overlay_db_live_fields(code: str, db: Session) -> Optional[Dict[str, Any]]:
    """Merge persisted live-refresh fields from `skin_conditions` into the catalog monograph."""
    entry = get_condition_by_code(code)
    if entry is None:
        return None
    if db is None:
        return entry
    try:
        from app.models.tables import SkinConditionRecord

        row = (
            db.query(SkinConditionRecord)
            .filter(SkinConditionRecord.code == entry["code"])
            .first()
        )
        if not row:
            return entry
        has_live = bool(row.live_update_summary or row.live_sources_json or row.last_live_refresh_at)
        if not has_live:
            return entry

        live_sources: List[Dict[str, str]] = list(entry.get("live_sources") or [])
        if row.live_sources_json:
            try:
                parsed = json.loads(row.live_sources_json)
                live_sources = _safe_sources_list(parsed)
            except Exception:
                pass
        refresh_dt = _parse_iso_dt(row.last_live_refresh_at)
        refresh_iso = refresh_dt.isoformat() if refresh_dt else entry.get("last_live_refresh_at")
        updated_dt = _parse_iso_dt(row.updated_at)
        updated_iso = updated_dt.isoformat() if updated_dt else entry.get("last_updated")
        summary = row.live_update_summary if row.live_update_summary is not None else entry.get("live_update_summary")

        merged = dict(entry)
        merged["live_update_summary"] = summary
        merged["live_sources"] = live_sources
        merged["last_live_refresh_at"] = refresh_iso
        merged["last_updated"] = updated_iso

        _apply_live_fields_to_cache(entry["code"], summary, live_sources, refresh_iso, updated_iso)
        return merged
    except Exception as exc:
        logger.warning("overlay_db_live_fields failed for '%s': %s", code, exc)
        return entry


def refresh_condition_live(
    code: str,
    db: Optional[Session] = None,
    force: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    On-demand live auto-refresh for a skin condition monograph (default 24h TTL).
    Persists refreshed summary/sources to `skin_conditions` when `db` is provided
    and updates the in-memory singleton cache.
    """
    entry = overlay_db_live_fields(code, db) if db is not None else get_condition_by_code(code)
    if entry is None:
        return None

    if not force and not is_condition_live_stale(entry):
        return entry

    sources = _fetch_live_condition_updates(entry["name"], entry.get("icd10_codes") or [])
    if not sources:
        # Avoid clobbering existing cached live info when offline or during pytest
        return entry

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    summary = _summarize_live_sources(entry["name"], sources)

    if db is not None:
        try:
            from app.models.tables import SkinConditionRecord

            row = (
                db.query(SkinConditionRecord)
                .filter(SkinConditionRecord.code == entry["code"])
                .first()
            )
            sources_json = json.dumps(sources, ensure_ascii=False)
            if row is None:
                row = SkinConditionRecord(
                    code=entry["code"][:64],
                    name=entry["name"][:180],
                    short_name=entry["short_name"][:120],
                    tier=entry["tier"][:32],
                    clinical_group=entry["clinical_group"][:64],
                    urgency=entry["urgency"][:32],
                    risk_level=entry["risk_level"][:24],
                    icd10_codes_json=json.dumps(entry.get("icd10_codes") or [], ensure_ascii=False),
                    synonyms_json=json.dumps(entry.get("synonyms") or [], ensure_ascii=False),
                    description=entry.get("description") or "",
                    profile_json=_build_profile_json(entry),
                    live_update_summary=summary,
                    live_sources_json=sources_json,
                    last_live_refresh_at=now_dt,
                    updated_at=now_dt,
                )
                db.add(row)
            else:
                row.live_update_summary = summary
                row.live_sources_json = sources_json
                row.last_live_refresh_at = now_dt
                row.updated_at = now_dt
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Failed persisting live refresh for '%s': %s", entry["code"], exc)

    updated = _apply_live_fields_to_cache(entry["code"], summary, sources, now_iso, now_iso)
    if updated is not None:
        return updated

    entry["live_update_summary"] = summary
    entry["live_sources"] = sources
    entry["last_live_refresh_at"] = now_iso
    entry["last_updated"] = now_iso
    return entry


def localize_live_summary(entry: Dict[str, Any], lang: str = "en") -> Dict[str, Any]:
    """
    Optionally translate a condition entry's `live_update_summary` into `lang` using the
    thread-safe TTL-cached Gemini translator when online (graceful no-op during pytest/offline).
    """
    if not isinstance(entry, dict):
        return entry
    out = _copy_condition(entry)
    summary = str(out.get("live_update_summary") or "").strip()
    if not summary:
        return out
    try:
        from ml.condition_translations import normalize_lang

        lang_code = normalize_lang(lang)
        if lang_code == "en":
            return out
        from ml.vision_hybrid import translate_dynamic_texts_with_gemini

        translated = translate_dynamic_texts_with_gemini([summary], lang_code)
        if translated and translated[0]:
            out["live_update_summary"] = translated[0]
            out["live_update_summary_lang"] = lang_code
    except Exception:
        pass
    return out


def seed_skin_conditions_table(db: Session) -> int:
    """
    Fast, idempotent sync from the catalog cache into `skin_conditions`.
    Returns 0 immediately (<5ms) when DB row count already covers the seed.
    """
    from app.models.tables import SkinConditionRecord

    state = _get_state()
    if state is None:
        return 0
    items: List[Dict[str, Any]] = state["items"]
    if not items:
        return 0

    existing_count = db.query(func.count(SkinConditionRecord.id)).scalar() or 0
    if existing_count >= len(items):
        return 0

    existing_codes = {row[0] for row in db.query(SkinConditionRecord.code).all()}
    now_dt = datetime.now(timezone.utc)
    to_insert: List[SkinConditionRecord] = []

    for entry in items:
        if entry["code"] in existing_codes:
            continue
        to_insert.append(
            SkinConditionRecord(
                code=entry["code"][:64],
                name=entry["name"][:180],
                short_name=entry["short_name"][:120],
                tier=entry["tier"][:32],
                clinical_group=entry["clinical_group"][:64],
                urgency=entry["urgency"][:32],
                risk_level=entry["risk_level"][:24],
                icd10_codes_json=json.dumps(entry.get("icd10_codes") or [], ensure_ascii=False),
                synonyms_json=json.dumps(entry.get("synonyms") or [], ensure_ascii=False),
                description=entry.get("description") or "",
                profile_json=_build_profile_json(entry),
                live_update_summary=entry.get("live_update_summary"),
                live_sources_json=(
                    json.dumps(entry["live_sources"], ensure_ascii=False)
                    if entry.get("live_sources")
                    else None
                ),
                last_live_refresh_at=_parse_iso_dt(entry.get("last_live_refresh_at")),
                updated_at=now_dt,
            )
        )

    if not to_insert:
        return 0

    try:
        db.bulk_save_objects(to_insert)
        db.commit()
        return len(to_insert)
    except Exception:
        db.rollback()
        raise
