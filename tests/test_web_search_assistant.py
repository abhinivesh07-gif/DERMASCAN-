"""
Tests for DermaScan Chitti Real-Time Live Web Search & Cited Sources.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.main import app  # noqa: E402
from app.services import assistant_service, web_search_service  # noqa: E402


client = TestClient(app)


def test_should_search_web_routing():
    # Greetings & trivial prompts should NOT hit the web
    assert web_search_service.should_search_web("hi") is False
    assert web_search_service.should_search_web("Hello!") is False
    assert web_search_service.should_search_web("Thank you") is False
    assert web_search_service.should_search_web("25 * 14") is False
    assert web_search_service.should_search_web("Explain my latest scan result") is False
    assert web_search_service.should_search_web("remember that my skin is dry") is False

    # Disabled toggle skips web search
    assert web_search_service.should_search_web("Who is the current President of India?", web_search=False) is False

    # Current events, factual, tech, & dermatology research queries DO search the web
    assert web_search_service.should_search_web("Who is the current President of India?") is True
    assert web_search_service.should_search_web("latest 2026 guidelines for eczema") is True
    assert web_search_service.should_search_web("Python latest release version 2026") is True
    assert web_search_service.should_search_web("Explain my latest scan and latest research on acne") is True

    # Pure attachment summary skips search unless freshness asked
    assert web_search_service.should_search_web("Summarize this file", has_attachment=True) is False
    assert web_search_service.should_search_web("Compare with latest 2026 guidelines", has_attachment=True) is True


def test_clean_search_query_and_classification():
    assert web_search_service.clean_search_query("Can you please search the web for eczema treatments 2026?") == "eczema treatments 2026"
    assert web_search_service.is_medical_or_skin_query("atopic dermatitis eczema treatment") is True
    assert web_search_service.is_medical_or_skin_query("latest Python release 2026") is False
    assert web_search_service.is_time_sensitive_query("latest news today 2026") is True


def test_provider_parsers_and_deduplication():
    fake_client = MagicMock()

    # Google News RSS
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss><channel><item>
      <title>New Eczema Guidelines 2026 - Dermatology Times</title>
      <link>https://example.com/eczema-2026?utm_source=test</link>
      <pubDate>Fri, 10 Jul 2026 07:00:00 GMT</pubDate>
      <source>Dermatology Times</source>
      <description>&lt;a href="https://example.com"&gt;Updated guidance&lt;/a&gt; for patients.</description>
    </item></channel></rss>"""
    r_gnews = MagicMock(status_code=200, text=rss_xml)
    fake_client.get.return_value = r_gnews
    gnews_items = web_search_service._search_google_news_rss(fake_client, "eczema 2026")
    assert len(gnews_items) == 1
    assert gnews_items[0]["source"] == "Dermatology Times"
    assert gnews_items[0]["published"] == "10 Jul 2026"
    assert "<a" not in gnews_items[0]["snippet"]

    # Wikipedia JSON
    fake_client.get.return_value = MagicMock(
        status_code=200,
        json=lambda: {
            "query": {
                "pages": {
                    "1": {
                        "index": 1,
                        "title": "Atopic dermatitis",
                        "fullurl": "https://en.wikipedia.org/wiki/Atopic_dermatitis",
                        "extract": "Atopic dermatitis is a chronic inflammatory skin condition.",
                    }
                }
            }
        },
    )
    wiki_items = web_search_service._search_wikipedia(fake_client, "atopic dermatitis")
    assert len(wiki_items) == 1
    assert wiki_items[0]["source"] == "Wikipedia"

    # MedlinePlus XML
    mp_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <nlmSearchResult><list><document url="https://medlineplus.gov/eczema.html">
      <content name="title">Eczema</content>
      <content name="FullSummary">&lt;p&gt;Eczema causes itchy, inflamed skin.&lt;/p&gt;</content>
    </document></list></nlmSearchResult>"""
    fake_client.get.return_value = MagicMock(status_code=200, text=mp_xml)
    mp_items = web_search_service._search_medlineplus(fake_client, "eczema")
    assert len(mp_items) == 1
    assert mp_items[0]["source"] == "NIH MedlinePlus"
    assert "itchy, inflamed skin" in mp_items[0]["snippet"]

    # PubMed JSON (esearch + esummary)
    fake_client.get.side_effect = [
        MagicMock(status_code=200, json=lambda: {"esearchresult": {"idlist": ["12345678"]}}),
        MagicMock(
            status_code=200,
            json=lambda: {
                "result": {
                    "12345678": {
                        "title": "2026 Atopic Dermatitis Consensus.",
                        "source": "BMJ",
                        "pubdate": "2026 Jul 29",
                        "authors": [{"name": "Chu AWL"}],
                    }
                }
            },
        ),
    ]
    pm_items = web_search_service._search_pubmed(fake_client, "atopic dermatitis")
    assert len(pm_items) == 1
    assert pm_items[0]["url"] == "https://pubmed.ncbi.nlm.nih.gov/12345678/"
    assert "PubMed" in pm_items[0]["source"]

    # Deduplication across providers
    deduped = web_search_service._dedupe_and_rank(
        {
            "google_news": [
                {"title": "Duplicate", "url": "https://example.com/a?utm_source=x", "source": "News", "published": "", "snippet": ""},
            ],
            "wikipedia": [
                {"title": "Duplicate", "url": "https://example.com/a/", "source": "Wiki", "published": "", "snippet": ""},
                wiki_items[0],
            ],
            "medlineplus": mp_items,
            "pubmed": pm_items,
        },
        time_sensitive=False,
        is_medical=True,
        max_results=6,
    )
    urls = [d["url"] for d in deduped]
    assert len(urls) == 4
    assert len(set(urls)) == 4


def test_chat_api_live_web_sources_and_persistence():
    mock_payload = {
        "query": "latest eczema research 2026",
        "searched_at": "2026-12-26",
        "providers_used": ["pubmed", "medlineplus"],
        "results": [
            {
                "title": "New Eczema Guidelines 2026",
                "url": "https://pubmed.ncbi.nlm.nih.gov/42526949/",
                "source": "PubMed · BMJ",
                "published": "2026 Jul 29",
                "snippet": "Updated personalized atopic dermatitis guidance.",
            },
            {
                "title": "Eczema",
                "url": "https://medlineplus.gov/eczema.html",
                "source": "NIH MedlinePlus",
                "published": "Authoritative Health Guide",
                "snippet": "Eczema is a term for groups of conditions causing inflamed skin.",
            },
        ],
    }

    with (
        TestClient(app) as tc,
        patch.object(assistant_service, "search_live_web", return_value=mock_payload) as mock_search,
        patch.object(assistant_service, "_call_optional_cloud_llm", return_value="According to **[PubMed · BMJ]**, new 2026 guidelines focus on personalized care."),
    ):
        resp = tc.post(
            "/api/assistant/chat",
            json={"message": "What are the latest eczema research updates in 2026?", "web_search": True},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert mock_search.called
        assert data["web_search_used"] is True
        assert data["mode"] == "llm_api_web"
        assert len(data["sources"]) == 2
        assert data["sources"][0]["url"] == "https://pubmed.ncbi.nlm.nih.gov/42526949/"

        # Saved conversation retains sources on reload
        conv_id = data["conversation_id"]
        conv_resp = tc.get(f"/api/assistant/conversations/{conv_id}")
        assert conv_resp.status_code == 200
        msgs = conv_resp.json()["messages"]
        bot_msg = [m for m in msgs if m["role"] == "assistant"][-1]
        assert bot_msg["web_search_used"] is True
        assert len(bot_msg["sources"]) == 2
        assert bot_msg["sources"][0]["source"] == "PubMed · BMJ"

        # Cleanup saved test conversation
        tc.delete(f"/api/assistant/conversations/{conv_id}")


def test_chat_api_web_search_disabled_and_fallback_and_safety():
    with TestClient(app) as tc:
        # 1. web_search=False skips search completely
        with patch.object(assistant_service, "search_live_web") as mock_search:
            resp = tc.post(
                "/api/assistant/chat",
                json={"message": "What are the latest eczema updates in 2026?", "web_search": False},
            )
            assert resp.status_code == 200
            assert not mock_search.called
            assert resp.json()["web_search_used"] is False
            assert resp.json()["sources"] == []

        # 2. Prescription refusal guardrail ALWAYS runs before web search
        with patch.object(assistant_service, "search_live_web") as mock_search:
            resp = tc.post(
                "/api/assistant/chat",
                json={"message": "Prescribe me a steroid cream dosage for eczema in 2026", "web_search": True},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert not mock_search.called
            assert data["mode"] == "safety_guardrail"
            assert data["web_search_used"] is False

        # 3. Cloud LLM busy -> graceful web_search_fallback with clickable links
        mock_payload = {
            "query": "current president of India",
            "searched_at": "2026-12-26",
            "providers_used": ["google_news"],
            "results": [
                {
                    "title": "Envoys present credentials to President Murmu",
                    "url": "https://news.google.com/rss/articles/example",
                    "source": "DD News",
                    "published": "26 Dec 2026",
                    "snippet": "Latest official update.",
                }
            ],
        }
        with (
            patch.object(assistant_service, "search_live_web", return_value=mock_payload),
            patch.object(assistant_service, "_call_optional_cloud_llm", return_value=None),
        ):
            resp = tc.post(
                "/api/assistant/chat",
                json={"message": "Who is the current president of India?", "web_search": True},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["mode"] == "web_search_fallback"
            assert data["web_search_used"] is True
            assert "President Murmu" in data["reply"]
            assert len(data["sources"]) == 1

        # 4. Web search failure never throws 500
        with (
            patch.object(assistant_service, "search_live_web", side_effect=RuntimeError("network down")),
            patch.object(assistant_service, "_call_optional_cloud_llm", return_value=None),
        ):
            resp = tc.post(
                "/api/assistant/chat",
                json={"message": "Latest dermatology news 2026", "web_search": True},
            )
            assert resp.status_code == 200


def test_assistant_status_exposes_web_search():
    resp = client.get("/api/assistant/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["web_search_enabled"] is True
    assert "google_news_rss" in data["web_search_providers"]
    assert "nih_pubmed" in data["web_search_providers"]
