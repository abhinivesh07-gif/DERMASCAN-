"""
Real-Time Live Web Search & Grounding Service for DermaScan Chitti.

Connects the AI assistant to live, day-by-day web knowledge using sanctioned,
zero-API-key, zero-CAPTCHA public APIs (plus optional Tavily / Serper keys):
  1. Google News RSS (`news.google.com/rss/search`) — live current events & releases
  2. Wikipedia Action API (`en.wikipedia.org/w/api.php`) — factual encyclopedia extracts
  3. NIH MedlinePlus Health Topics (`wsearch.nlm.nih.gov`) — authoritative skin/health guides
  4. NIH PubMed E-Utilities (`eutils.ncbi.nlm.nih.gov`) — latest peer-reviewed dermatology research

Uses only existing `httpx` + Python stdlib (zero extra dependencies, tiny RAM footprint).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import html
import logging
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
import xml.etree.ElementTree as ET

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_USER_AGENT = "DermaScanAI/1.0 (https://github.com/abhinivesh07-gif/DERMASCAN-; educational-health-assistant)"
_CACHE_TTL_SEC = 600.0  # 10 minutes
_MAX_CACHE_ENTRIES = 128

_STATE_LOCK = threading.Lock()
_HTTP_CLIENT: Optional[httpx.Client] = None
_SEARCH_CACHE: Dict[Tuple[str, bool, int], Tuple[float, Dict[str, Any]]] = {}

_GREETING_ONLY_RE = re.compile(
    r"^(?:hi+|hello+|hey+|hlo+|yo+|good\s+(?:morning|afternoon|evening|night)|"
    r"namaste|vanakkam|salam|salaam|assalamu?\s+alaikum|thanks?|thank\s+you|"
    r"thx|ty|ok(?:ay)?|cool|great|awesome|nice|bye+|goodbye|see\s+you|how\s+are\s+you|"
    r"how\s+r\s+u|who\s+are\s+you|what(?:'s|\s+is)\s+your\s+name)[\s!.,?]*$",
    re.IGNORECASE,
)

_FRESHNESS_TERMS = (
    "latest",
    "today",
    "yesterday",
    "tonight",
    "this week",
    "this month",
    "this year",
    "current",
    "currently",
    "right now",
    "now",
    "news",
    "update",
    "updates",
    "recent",
    "recently",
    "new ",
    "release",
    "released",
    "version",
    "score",
    "winner",
    "won",
    "price",
    "weather",
    "election",
    "president",
    "prime minister",
    "ceo",
    "guideline",
    "guidelines",
    "research",
    "study",
    "studies",
    "trial",
    "2025",
    "2026",
    "2027",
    "search",
    "google",
    "web",
    "online",
    "look up",
    "find out",
)

_QUESTION_STARTERS = (
    "who ",
    "what ",
    "what's ",
    "when ",
    "where ",
    "why ",
    "how ",
    "which ",
    "is ",
    "are ",
    "can ",
    "does ",
    "do ",
    "did ",
    "tell me ",
    "explain ",
    "compare ",
    "difference between ",
    "define ",
    "list ",
)

_MEDICAL_TERMS = (
    "skin",
    "dermatolog",
    "eczema",
    "atopic",
    "psoriasis",
    "acne",
    "pimple",
    "rash",
    "itch",
    "mole",
    "nevus",
    "melanoma",
    "carcinoma",
    "lesion",
    "keratosis",
    "vitiligo",
    "melasma",
    "rosacea",
    "urticaria",
    "hives",
    "fungal",
    "ringworm",
    "tinea",
    "shingles",
    "herpes",
    "scabies",
    "wart",
    "dandruff",
    "seborrheic",
    "alopecia",
    "hair loss",
    "hair fall",
    "nail",
    "xerosis",
    "dry skin",
    "oily skin",
    "sunscreen",
    "spf",
    "uv ",
    "allergy",
    "allergic",
    "blister",
    "boil",
    "infection",
    "symptom",
    "treatment",
    "therapy",
    "disease",
    "condition",
    "health",
    "medical",
    "clinical",
    "doctor",
    "hospital",
    "biopsy",
    "dermoscopy",
    "collagen",
    "retinol",
    "niacinamide",
    "salicylic",
    "ceramide",
    "hyaluronic",
    "prickly heat",
    "miliaria",
    "hyperpigmentation",
    "dark spot",
    "stretch mark",
    "scarring",
    "scar ",
    "burn ",
    "wound",
    "ulcer",
    "fever",
    "diabetes",
    "thyroid",
    "vitamin",
)

_FILLER_PREFIX_RE = re.compile(
    r"^(?:please\s+|hey\s+|hi\s+|chitti\s+|dermascan\s+chitti\s+|"
    r"can\s+you\s+|could\s+you\s+|would\s+you\s+|"
    r"search\s+(?:the\s+)?(?:web|online|google|internet)\s+(?:for|about)\s+|"
    r"look\s+up\s+|find\s+(?:out\s+)?(?:about\s+)?|"
    r"tell\s+me\s+(?:about\s+)?|give\s+me\s+(?:details\s+(?:on|about)\s+)?)+",
    re.IGNORECASE,
)

_PERSONAL_SCAN_RE = re.compile(
    r"\b(?:my\s+(?:latest\s+)?(?:scan|result|analysis|report|photo|image)|"
    r"analysis\s*#\d+|explain\s+my\s+(?:latest|last|recent))\b",
    re.IGNORECASE,
)


def _get_http_client() -> httpx.Client:
    global _HTTP_CLIENT
    with _STATE_LOCK:
        if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
            _HTTP_CLIENT = httpx.Client(
                headers={"User-Agent": _USER_AGENT, "Accept-Language": "en-IN,en;q=0.9"},
                follow_redirects=True,
                limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
            )
        return _HTTP_CLIENT


def _strip_html(text: str) -> str:
    if not text:
        return ""
    unescaped = html.unescape(text)
    cleaned = re.sub(r"<[^>]+>", " ", unescaped)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _normalize_url(url: str) -> str:
    try:
        parsed = urlparse((url or "").strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return ""
        # Strip tracking query parameters for deduplication
        q = [(k, v) for k, v in parse_qsl(parsed.query) if not k.lower().startswith(("utm_", "oc", "fbclid", "gclid"))]
        return urlunparse((parsed.scheme, parsed.netloc.lower(), parsed.path.rstrip("/"), "", urlencode(q), ""))
    except Exception:
        return ""


def _safe_url(url: str) -> str:
    raw = (url or "").strip()
    if raw.startswith(("https://", "http://")):
        return raw
    return ""


def is_medical_or_skin_query(query: str) -> bool:
    q = f" {(query or '').lower()} "
    return any(term in q for term in _MEDICAL_TERMS)


def is_time_sensitive_query(query: str) -> bool:
    q = f" {(query or '').lower()} "
    return any(term in q for term in _FRESHNESS_TERMS)


def clean_search_query(raw: str, max_len: int = 160) -> str:
    text = re.sub(r"\s+", " ", (raw or "").strip())
    text = _FILLER_PREFIX_RE.sub("", text).strip(" ?!.,;:'\"")
    if len(text) < 2:
        text = re.sub(r"\s+", " ", (raw or "").strip()).strip(" ?!.,;:'\"")
    if len(text) > max_len:
        text = text[:max_len].rsplit(" ", 1)[0].strip()
    return text


def should_search_web(message: str, web_search: bool = True, has_attachment: bool = False) -> bool:
    """Decide whether a user turn benefits from real-time web lookup."""
    if not web_search or not settings.ENABLE_WEB_SEARCH:
        return False
    clean = (message or "").strip()
    if len(clean) < 3:
        return False
    if _GREETING_ONLY_RE.match(clean):
        return False

    low = f" {clean.lower()} "
    wants_fresh = any(term in low for term in _FRESHNESS_TERMS)

    # Pure personal memory / teaching instructions shouldn't hit the web
    if re.match(r"^(?:please\s+)?(?:remember|note|save|learn)\s+that\s+", clean, re.IGNORECASE) and not wants_fresh:
        return False

    # Pure arithmetic expressions like "25 * 14" don't need web search
    if re.fullmatch(r"[\d\s+\-*/x×().=%?]+", clean):
        return False

    # Pure "explain my latest scan" prompts don't need external search unless asking for external latest info/research
    if _PERSONAL_SCAN_RE.search(clean):
        remainder = _PERSONAL_SCAN_RE.sub(" ", clean).lower()
        if not any(term in f" {remainder} " for term in _FRESHNESS_TERMS):
            return False

    # For file/image-only generic summary prompts, rely directly on the file unless user asks for external/latest info
    if has_attachment and not wants_fresh and len(clean.split()) <= 10:
        if any(k in low for k in ("this image", "this photo", "this file", "this document", "this pdf", "summary", "summarize")):
            return False

    if wants_fresh or "?" in clean or any(low.lstrip().startswith(s) for s in _QUESTION_STARTERS):
        return True

    # Any substantive multi-word query (>= 3 meaningful words) gets live grounding
    words = [w for w in re.findall(r"[a-zA-Z0-9]+", clean) if len(w) >= 2]
    return len(words) >= 3


def _search_tavily(client: httpx.Client, query: str, limit: int = 5) -> List[Dict[str, str]]:
    api_key = (settings.TAVILY_API_KEY or os.getenv("TAVILY_API_KEY") or "").strip()
    if not api_key:
        return []
    resp = client.post(
        "https://api.tavily.com/search",
        json={
            "api_key": api_key,
            "query": query,
            "search_depth": "basic",
            "max_results": limit,
            "include_answer": False,
        },
        timeout=httpx.Timeout(4.5, connect=2.5),
    )
    if resp.status_code >= 400:
        logger.warning("Tavily search HTTP %s", resp.status_code)
        return []
    out: List[Dict[str, str]] = []
    for item in (resp.json().get("results") or [])[:limit]:
        url = _safe_url(item.get("url", ""))
        title = _strip_html(item.get("title", ""))
        if not url or not title:
            continue
        domain = urlparse(url).netloc.replace("www.", "")
        out.append(
            {
                "title": title[:180],
                "url": url,
                "source": domain or "Web",
                "published": str(item.get("published_date") or "")[:32],
                "snippet": _strip_html(item.get("content", ""))[:420],
            }
        )
    return out


def _search_serper(client: httpx.Client, query: str, limit: int = 5) -> List[Dict[str, str]]:
    api_key = (settings.SERPER_API_KEY or os.getenv("SERPER_API_KEY") or "").strip()
    if not api_key:
        return []
    resp = client.post(
        "https://google.serper.dev/search",
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
        json={"q": query, "num": limit, "gl": "in"},
        timeout=httpx.Timeout(4.5, connect=2.5),
    )
    if resp.status_code >= 400:
        logger.warning("Serper search HTTP %s", resp.status_code)
        return []
    out: List[Dict[str, str]] = []
    for item in (resp.json().get("organic") or [])[:limit]:
        url = _safe_url(item.get("link", ""))
        title = _strip_html(item.get("title", ""))
        if not url or not title:
            continue
        domain = urlparse(url).netloc.replace("www.", "")
        out.append(
            {
                "title": title[:180],
                "url": url,
                "source": domain or "Web",
                "published": str(item.get("date") or "")[:32],
                "snippet": _strip_html(item.get("snippet", ""))[:420],
            }
        )
    return out


def _search_google_news_rss(client: httpx.Client, query: str, limit: int = 4) -> List[Dict[str, str]]:
    resp = client.get(
        "https://news.google.com/rss/search",
        params={"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"},
        timeout=httpx.Timeout(4.0, connect=2.5),
    )
    if resp.status_code >= 400 or not resp.text:
        return []
    root = ET.fromstring(resp.text)
    out: List[Dict[str, str]] = []
    for it in root.findall(".//item")[:limit]:
        title = _strip_html(it.findtext("title") or "")
        link = _safe_url(it.findtext("link") or "")
        if not title or not link:
            continue
        pub_raw = (it.findtext("pubDate") or "").strip()
        pub_short = pub_raw
        m_date = re.search(r"(\d{1,2}\s+[A-Za-z]{3}\s+\d{4})", pub_raw)
        if m_date:
            pub_short = m_date.group(1)
        source_el = it.find("source")
        src_name = _strip_html(source_el.text if source_el is not None and source_el.text else "")
        if not src_name and " - " in title:
            parts = title.rsplit(" - ", 1)
            if len(parts[1]) <= 40:
                title, src_name = parts[0].strip(), parts[1].strip()
        desc = _strip_html(it.findtext("description") or "")
        if desc and desc.lower().startswith(title.lower()[:32]):
            desc = ""
        snippet = desc[:340] if desc else (f"{title} (reported by {src_name or 'News'}, {pub_short})." if pub_short else title)
        out.append(
            {
                "title": title[:180],
                "url": link,
                "source": src_name or "Google News",
                "published": pub_short[:32],
                "snippet": snippet,
            }
        )
    return out


def _search_wikipedia(client: httpx.Client, query: str, limit: int = 3) -> List[Dict[str, str]]:
    resp = client.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": limit,
            "prop": "extracts|info",
            "exintro": 1,
            "explaintext": 1,
            "exchars": 400,
            "inprop": "url",
            "format": "json",
            "utf8": 1,
        },
        timeout=httpx.Timeout(4.0, connect=2.5),
    )
    if resp.status_code >= 400:
        logger.warning("Wikipedia API HTTP %s", resp.status_code)
        return []
    pages = (resp.json().get("query") or {}).get("pages") or {}
    ordered = sorted(pages.values(), key=lambda p: int(p.get("index") or 99))
    out: List[Dict[str, str]] = []
    for p in ordered[:limit]:
        title = _strip_html(str(p.get("title") or ""))
        url = _safe_url(str(p.get("fullurl") or ""))
        extract = _strip_html(str(p.get("extract") or ""))
        if not title or not url or not extract:
            continue
        out.append(
            {
                "title": title[:180],
                "url": url,
                "source": "Wikipedia",
                "published": "Live Encyclopedia",
                "snippet": extract[:400],
            }
        )
    return out


def _search_medlineplus(client: httpx.Client, query: str, limit: int = 2) -> List[Dict[str, str]]:
    resp = client.get(
        "https://wsearch.nlm.nih.gov/ws/query",
        params={"db": "healthTopics", "term": query, "retmax": limit},
        timeout=httpx.Timeout(4.0, connect=2.5),
    )
    if resp.status_code >= 400 or not resp.text:
        return []
    root = ET.fromstring(resp.text)
    out: List[Dict[str, str]] = []
    for doc in root.findall(".//document")[:limit]:
        url = _safe_url(doc.attrib.get("url", ""))
        title = ""
        summary = ""
        for content in doc.findall("content"):
            cname = content.attrib.get("name", "")
            val = _strip_html("".join(content.itertext()))
            if cname == "title" and val:
                title = val
            elif cname == "FullSummary" and val and not summary:
                summary = val
            elif cname == "snippet" and val and not summary:
                summary = val
        if not url or not title:
            continue
        out.append(
            {
                "title": title[:180],
                "url": url,
                "source": "NIH MedlinePlus",
                "published": "Authoritative Health Guide",
                "snippet": (summary or title)[:420],
            }
        )
    return out


def _search_pubmed(client: httpx.Client, query: str, limit: int = 2) -> List[Dict[str, str]]:
    # Strip generic conversational words so PubMed matches the actual medical topic accurately
    stop = {
        "what", "who", "when", "where", "why", "how", "are", "is", "the", "for", "and",
        "with", "about", "latest", "new", "recent", "update", "updates", "today", "now",
        "current", "news", "please", "tell", "give", "can", "you", "research", "guideline",
        "guidelines", "2025", "2026", "2027",
    }
    tokens = [w for w in re.findall(r"[a-zA-Z0-9-]+", query) if len(w) >= 3 and w.lower() not in stop]
    pm_query = " ".join(tokens[:8]) if tokens else query
    s_resp = client.get(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        params={"db": "pubmed", "term": pm_query, "retmode": "json", "retmax": limit, "sort": "relevance"},
        timeout=httpx.Timeout(3.5, connect=2.0),
    )
    if s_resp.status_code >= 400:
        return []
    ids = (s_resp.json().get("esearchresult") or {}).get("idlist") or []
    if not ids:
        return []
    d_resp = client.get(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
        params={"db": "pubmed", "id": ",".join(ids[:limit]), "retmode": "json"},
        timeout=httpx.Timeout(3.5, connect=2.0),
    )
    if d_resp.status_code >= 400:
        return []
    result_map = (d_resp.json().get("result") or {})
    out: List[Dict[str, str]] = []
    for uid in ids[:limit]:
        rec = result_map.get(str(uid))
        if not isinstance(rec, dict):
            continue
        title = _strip_html(str(rec.get("title") or "")).rstrip(".")
        if not title:
            continue
        journal = _strip_html(str(rec.get("source") or "PubMed"))
        pubdate = _strip_html(str(rec.get("pubdate") or ""))
        authors = [str(a.get("name") or "") for a in (rec.get("authors") or [])[:2] if isinstance(a, dict)]
        author_str = f" — {', '.join(authors)}" if authors else ""
        out.append(
            {
                "title": title[:180],
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{uid}/",
                "source": f"PubMed · {journal}"[:60],
                "published": pubdate[:32],
                "snippet": f"Peer-reviewed study ({journal}, {pubdate}){author_str}: {title}."[:400],
            }
        )
    return out


def _dedupe_and_rank(
    buckets: Dict[str, List[Dict[str, str]]],
    time_sensitive: bool,
    is_medical: bool,
    max_results: int,
) -> List[Dict[str, str]]:
    if time_sensitive:
        order = ["tavily", "serper", "google_news", "pubmed", "medlineplus", "wikipedia"]
    elif is_medical:
        order = ["tavily", "serper", "medlineplus", "pubmed", "wikipedia", "google_news"]
    else:
        order = ["tavily", "serper", "wikipedia", "google_news", "medlineplus", "pubmed"]

    # Round-robin across available providers so answers combine fresh news + authoritative references
    merged: List[Dict[str, str]] = []
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    max_len = max((len(buckets.get(k) or []) for k in order), default=0)

    for idx in range(max_len):
        for key in order:
            items = buckets.get(key) or []
            if idx >= len(items):
                continue
            item = items[idx]
            norm_u = _normalize_url(item.get("url", ""))
            norm_t = re.sub(r"[^a-z0-9]+", "", (item.get("title") or "").lower())[:72]
            if not norm_u or norm_u in seen_urls or (norm_t and norm_t in seen_titles):
                continue
            seen_urls.add(norm_u)
            if norm_t:
                seen_titles.add(norm_t)
            merged.append(item)
            if len(merged) >= max_results:
                return merged
    return merged


def _cache_get(key: Tuple[str, bool, int]) -> Optional[Dict[str, Any]]:
    now = time.monotonic()
    with _STATE_LOCK:
        entry = _SEARCH_CACHE.get(key)
        if not entry:
            return None
        ts, payload = entry
        if now - ts > _CACHE_TTL_SEC:
            _SEARCH_CACHE.pop(key, None)
            return None
        return payload


def _cache_set(key: Tuple[str, bool, int], payload: Dict[str, Any]) -> None:
    now = time.monotonic()
    with _STATE_LOCK:
        if len(_SEARCH_CACHE) >= _MAX_CACHE_ENTRIES:
            oldest_key = min(_SEARCH_CACHE, key=lambda k: _SEARCH_CACHE[k][0])
            _SEARCH_CACHE.pop(oldest_key, None)
        _SEARCH_CACHE[key] = (now, payload)


def get_active_web_providers() -> List[str]:
    providers: List[str] = []
    if (settings.TAVILY_API_KEY or os.getenv("TAVILY_API_KEY") or "").strip():
        providers.append("tavily")
    if (settings.SERPER_API_KEY or os.getenv("SERPER_API_KEY") or "").strip():
        providers.append("serper")
    providers.extend(["google_news_rss", "wikipedia", "nih_medlineplus", "nih_pubmed"])
    return providers


def search_live_web(
    query: str,
    is_medical: Optional[bool] = None,
    max_results: int = 6,
) -> Dict[str, Any]:
    """
    Search multiple sanctioned live web sources in parallel and return normalized,
    deduplicated results with publication dates and verifiable URLs.
    """
    clean_q = clean_search_query(query)
    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    empty_payload: Dict[str, Any] = {
        "query": clean_q,
        "searched_at": today_iso,
        "providers_used": [],
        "results": [],
    }
    if not clean_q or not settings.ENABLE_WEB_SEARCH:
        return empty_payload

    # Keep automated pytest runs offline & deterministic unless explicitly opted in
    if os.getenv("PYTEST_CURRENT_TEST") and os.getenv("DERMASCAN_ALLOW_TEST_WEB_SEARCH") != "1":
        return empty_payload

    med = is_medical_or_skin_query(clean_q) if is_medical is None else bool(is_medical)
    fresh = is_time_sensitive_query(clean_q)
    cache_key = (clean_q.lower(), med, max_results)
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    client = _get_http_client()
    tasks: Dict[str, Any] = {}
    if (settings.TAVILY_API_KEY or os.getenv("TAVILY_API_KEY") or "").strip():
        tasks["tavily"] = lambda: _search_tavily(client, clean_q, limit=max_results)
    if (settings.SERPER_API_KEY or os.getenv("SERPER_API_KEY") or "").strip():
        tasks["serper"] = lambda: _search_serper(client, clean_q, limit=max_results)

    # Always-on zero-key sanctioned live providers
    tasks["google_news"] = lambda: _search_google_news_rss(client, clean_q, limit=4)
    tasks["wikipedia"] = lambda: _search_wikipedia(client, clean_q, limit=3)
    if med:
        tasks["medlineplus"] = lambda: _search_medlineplus(client, clean_q, limit=2)
        tasks["pubmed"] = lambda: _search_pubmed(client, clean_q, limit=2)

    buckets: Dict[str, List[Dict[str, str]]] = {}
    providers_used: List[str] = []

    with ThreadPoolExecutor(max_workers=min(6, len(tasks))) as pool:
        future_map = {pool.submit(fn): name for name, fn in tasks.items()}
        for fut in as_completed(future_map, timeout=6.5):
            name = future_map[fut]
            try:
                items = fut.result() or []
                if items:
                    buckets[name] = items
                    providers_used.append(name)
            except Exception as exc:
                logger.warning("Live web provider '%s' failed for '%s': %s", name, clean_q, exc)

    results = _dedupe_and_rank(buckets, time_sensitive=fresh, is_medical=med, max_results=max_results)
    payload: Dict[str, Any] = {
        "query": clean_q,
        "searched_at": today_iso,
        "providers_used": providers_used,
        "results": results,
    }
    if results:
        _cache_set(cache_key, payload)
    return payload


def format_web_results_for_prompt(web_payload: Dict[str, Any]) -> str:
    results = (web_payload or {}).get("results") or []
    if not results:
        return ""
    searched_at = web_payload.get("searched_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    q = web_payload.get("query") or ""
    lines = [
        f"Live Web Search Results retrieved today ({searched_at}) for query: \"{q}\"",
        "Instructions: Use these up-to-date live web results to give an accurate, current, well-verified answer "
        "(like Gemini, ChatGPT, or Claude). Prefer the most recent dated sources when facts change over time. "
        "Cite source names naturally in your answer (e.g., '[Source Name]'), never invent URLs or statistics not "
        "supported by the results below, and if the sources conflict or don't fully confirm a detail, say so plainly. "
        "Still obey all medical safety rules (no prescriptions or drug dosages).",
    ]
    for i, item in enumerate(results, start=1):
        meta = " · ".join(x for x in [item.get("source"), item.get("published")] if x)
        meta_part = f" ({meta})" if meta else ""
        lines.append(
            f"[{i}] {item.get('title', 'Source')}{meta_part}\n"
            f"    Snippet: {item.get('snippet', '')}\n"
            f"    URL: {item.get('url', '')}"
        )
    return "\n".join(lines)


def build_web_fallback_reply(query: str, web_payload: Dict[str, Any]) -> str:
    """Clean Markdown fallback when Cloud LLM is temporarily busy but live web results succeeded."""
    results = (web_payload or {}).get("results") or []
    if not results:
        return ""
    today = web_payload.get("searched_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lines = [
        f"### Live Web Findings for \"{query}\" ({today})",
        "",
        "My main AI writer is temporarily busy, so here are the latest verified web results I found:",
        "",
    ]
    for item in results[:5]:
        title = item.get("title") or "Source"
        url = item.get("url") or ""
        src = item.get("source") or "Web"
        pub = f" ({item['published']})" if item.get("published") else ""
        snippet = item.get("snippet") or ""
        link_md = f"[{title}]({url})" if url else f"**{title}**"
        lines.append(f"• {link_md} — *{src}{pub}*")
        if snippet:
            lines.append(f"  {snippet}")
    lines.append("")
    lines.append("*Note: Educational web summary only — consult a qualified clinician for personal medical decisions.*")
    return "\n".join(lines)
