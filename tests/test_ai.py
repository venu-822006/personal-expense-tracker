"""Unit tests for Google Gemini AI endpoints (Interactions API mocked)."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


def _login_demo(api):
    res = api.post("/api/auth/demo", json={})
    assert res.status_code == 200
    return res.get_json()["user"]


def test_ai_requires_auth(client):
    assert client.get("/api/ai/status").status_code == 401


def test_ai_returns_503_when_key_missing(app, api):
    _login_demo(api)
    app.config["GEMINI_API_KEY"] = ""

    status = api.get("/api/ai/status").get_json()
    assert status["gemini_configured"] is False
    assert status["model"] == "gemini-3.5-flash-lite"

    res = api.post("/api/ai/parse-expense", json={"text": "Spent 120 at canteen"})
    assert res.status_code == 503


def test_ai_parse_insights_and_chat_with_gemini(app, api):
    _login_demo(api)
    app.config["GEMINI_API_KEY"] = "fake-test-key"
    app.config["GEMINI_MODEL"] = "gemini-3.5-flash-lite"

    mock_client = MagicMock()

    # 1. Parse expense (structured output)
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(
            {
                "type": "expense",
                "title": "College canteen chai",
                "amount": 145.0,
                "category_name": "Mess & Canteen",
                "transaction_date": "2026-12-21",
                "payment_method": "upi",
                "notes": "Canteen snack",
            }
        )
    )
    with patch("backend.ai_service._create_gemini_client", return_value=mock_client):
        res = api.post("/api/ai/parse-expense", json={"text": "Spent 145 on canteen chai via UPI"})
    assert res.status_code == 200, res.get_json()
    tx = res.get_json()["transaction"]
    assert tx["category_name"] == "Mess & Canteen"
    assert tx["amount"] == 145.0
    call_kwargs = mock_client.interactions.create.call_args.kwargs
    assert call_kwargs["model"] == "gemini-3.5-flash-lite"
    assert call_kwargs["store"] is False
    assert call_kwargs["response_format"]["mime_type"] == "application/json"

    # 2. Insights (structured output)
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(
            {
                "headline": "Balanced month with strong savings.",
                "health_score": 78,
                "highlights": ["Saved ₹7,591 this month."],
                "alerts": ["Outings & Fun is over budget by ₹160."],
                "tips": ["Cap weekend outings at ₹1,000 next month."],
            }
        )
    )
    with patch("backend.ai_service._create_gemini_client", return_value=mock_client):
        ins = api.post("/api/ai/insights", json={})
    assert ins.status_code == 200
    assert ins.get_json()["insights"]["health_score"] == 78

    # 3. Chat (plain text reply)
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text="Hostel / PG and Mess & Canteen together cost ₹7,450 this month."
    )
    with patch("backend.ai_service._create_gemini_client", return_value=mock_client):
        chat = api.post("/api/ai/chat", json={"message": "What is my hostel and mess total?"})
    assert chat.status_code == 200
    assert "₹7,450" in chat.get_json()["reply"]
