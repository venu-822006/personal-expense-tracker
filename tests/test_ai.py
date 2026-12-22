"""Unit tests for AI endpoints (local fallback + mocked Gemini Interactions API)."""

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


def test_ai_status_and_local_parse(api):
    _login_demo(api)

    status = api.get("/api/ai/status").get_json()
    assert "active_mode" in status
    assert status["model"] == "gemini-4-hydrogen"

    res = api.post(
        "/api/ai/parse-expense",
        json={"text": "2026-12-20 Spent ₹180 at college canteen on UPI"},
    )
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    tx = body["transaction"]
    assert body["mode"] == "local_fallback"
    assert tx["type"] == "expense"
    assert tx["amount"] == 180.0
    assert tx["category_name"] == "Mess & Canteen"
    assert tx["payment_method"] == "upi"
    assert tx["transaction_date"] == "2026-12-20"
    assert tx["title"] == "College canteen"


def test_ai_local_insights_and_chat(api):
    _login_demo(api)

    ins = api.post("/api/ai/insights", json={})
    assert ins.status_code == 200
    data = ins.get_json()
    assert data["mode"] == "local_fallback"
    assert 0 <= data["insights"]["health_score"] <= 100
    assert len(data["insights"]["tips"]) >= 1

    chat = api.post("/api/ai/chat", json={"message": "Where did I spend the most?"})
    assert chat.status_code == 200
    reply = chat.get_json()["reply"]
    assert "Hostel / PG" in reply
    assert "₹" in reply


def test_ai_gemini_interactions_api_integration(app, api):
    _login_demo(api)
    app.config["GEMINI_API_KEY"] = "fake-test-key"
    app.config["GEMINI_MODEL"] = "gemini-4-hydrogen"

    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(
            {
                "type": "expense",
                "title": "Lab Manual Printout",
                "amount": 240.0,
                "category_name": "Books & Stationery",
                "transaction_date": "2026-12-21",
                "payment_method": "cash",
                "notes": "DBMS lab record",
            }
        )
    )

    with patch("backend.ai_service._create_gemini_client", return_value=mock_client):
        res = api.post("/api/ai/parse-expense", json={"text": "Printed DBMS lab manual for 240 cash"})

    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["mode"] == "gemini"
    assert body["transaction"]["category_name"] == "Books & Stationery"
    assert body["transaction"]["amount"] == 240.0

    # Verify modern Interactions API contract (store=False, response_format, current model)
    call_kwargs = mock_client.interactions.create.call_args.kwargs
    assert call_kwargs["model"] == "gemini-4-hydrogen"
    assert call_kwargs["store"] is False
    assert call_kwargs["response_format"]["type"] == "text"
    assert call_kwargs["response_format"]["mime_type"] == "application/json"
    assert "schema" in call_kwargs["response_format"]
