"""Comprehensive API & security tests for LedgerFlow."""

from __future__ import annotations

import csv
import io
from datetime import date


def _register_user(api, name="Alice", email="alice@example.com", password="Password123!", currency=None):
    payload = {"name": name, "email": email, "password": password}
    if currency is not None:
        payload["currency"] = currency
    res = api.post("/api/auth/register", json=payload)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["user"]


def test_health_and_index_render(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.get_json()
    assert body["status"] == "ok"
    assert body["connected"] is True

    page = client.get("/")
    assert page.status_code == 200
    assert b'name="csrf-token"' in page.data
    assert b"LedgerFlow" in page.data


def test_csrf_enforced_on_mutations(client):
    res = client.post("/api/auth/register", json={"name": "NoCsrf", "email": "x@y.com", "password": "Password123!"})
    assert res.status_code == 403


def test_auth_lifecycle_and_profile_update(api):
    me_anon = api.get("/api/auth/me").get_json()
    assert me_anon["authenticated"] is False

    # Protected route requires login
    assert api.get("/api/transactions").status_code == 401

    user = _register_user(api)
    assert user["currency"] == "INR"

    # Duplicate email rejected
    dup = api.post(
        "/api/auth/register",
        json={"name": "Alice2", "email": "alice@example.com", "password": "Password123!"},
    )
    assert dup.status_code == 409

    # Profile update
    upd = api.patch("/api/auth/profile", json={"name": "Alice Chen", "currency": "EUR"})
    assert upd.status_code == 200
    assert upd.get_json()["user"]["name"] == "Alice Chen"
    assert upd.get_json()["user"]["currency"] == "EUR"

    # Logout & login
    assert api.post("/api/auth/logout").status_code == 200
    assert api.get("/api/auth/me").get_json()["authenticated"] is False

    bad_pw = api.post("/api/auth/login", json={"email": "alice@example.com", "password": "wrongpassword"})
    assert bad_pw.status_code == 401

    ok_login = api.post("/api/auth/login", json={"email": "alice@example.com", "password": "Password123!"})
    assert ok_login.status_code == 200
    assert ok_login.get_json()["user"]["email"] == "alice@example.com"


def test_categories_crud_and_delete_guard(api):
    _register_user(api)

    cats = api.get("/api/categories").get_json()["categories"]
    assert len(cats) >= 8

    created = api.post(
        "/api/categories",
        json={"name": "Subscriptions", "type": "expense", "color": "#4F46E5", "icon": "tag"},
    )
    assert created.status_code == 201
    cat_id = created.get_json()["category"]["id"]

    # Case-insensitive duplicate blocked
    dup = api.post(
        "/api/categories",
        json={"name": "subscriptions", "type": "expense", "color": "#4F46E5", "icon": "tag"},
    )
    assert dup.status_code == 409

    # Attach a transaction and confirm delete returns 409 Conflict
    tx_res = api.post(
        "/api/transactions",
        json={
            "type": "expense",
            "title": "Cloud Hosting",
            "amount": "19.99",
            "transaction_date": date.today().isoformat(),
            "category_id": cat_id,
            "payment_method": "card",
        },
    )
    assert tx_res.status_code == 201
    tx_id = tx_res.get_json()["transaction"]["id"]

    blocked = api.delete(f"/api/categories/{cat_id}")
    assert blocked.status_code == 409

    # Delete tx then category succeeds
    assert api.delete(f"/api/transactions/{tx_id}").status_code == 200
    assert api.delete(f"/api/categories/{cat_id}").status_code == 200


def test_transactions_validation_filtering_and_csv_safety(api):
    _register_user(api)
    cats = api.get("/api/categories").get_json()["categories"]
    exp_cat = next(c for c in cats if c["type"] == "expense")
    inc_cat = next(c for c in cats if c["type"] == "income")
    today = date.today().isoformat()

    # Mismatched category type rejected
    bad = api.post(
        "/api/transactions",
        json={
            "type": "expense",
            "title": "Mismatch",
            "amount": 50,
            "transaction_date": today,
            "category_id": inc_cat["id"],
        },
    )
    assert bad.status_code == 400

    # Negative / zero amount rejected
    bad_amt = api.post(
        "/api/transactions",
        json={
            "type": "expense",
            "title": "Zero",
            "amount": 0,
            "transaction_date": today,
            "category_id": exp_cat["id"],
        },
    )
    assert bad_amt.status_code == 400

    # Create valid income & expense (expense title tests CSV formula neutralization)
    inc_res = api.post(
        "/api/transactions",
        json={
            "type": "income",
            "title": "Salary Payment",
            "amount": "3500.50",
            "transaction_date": today,
            "category_id": inc_cat["id"],
            "payment_method": "bank_transfer",
        },
    )
    assert inc_res.status_code == 201

    exp_res = api.post(
        "/api/transactions",
        json={
            "type": "expense",
            "title": "=SUM(1,2) Espresso",
            "amount": "125.25",
            "transaction_date": today,
            "category_id": exp_cat["id"],
            "payment_method": "card",
            "notes": "Morning coffee",
        },
    )
    assert exp_res.status_code == 201
    exp_id = exp_res.get_json()["transaction"]["id"]

    # Search filter
    search_data = api.get("/api/transactions?search=Espresso").get_json()
    assert search_data["summary"]["count"] == 1
    assert search_data["summary"]["expense"] == 125.25

    # Summary math across all
    all_data = api.get("/api/transactions").get_json()
    assert all_data["summary"]["income"] == 3500.5
    assert all_data["summary"]["expense"] == 125.25
    assert all_data["summary"]["net"] == 3375.25

    # Update transaction
    upd = api.put(
        f"/api/transactions/{exp_id}",
        json={
            "type": "expense",
            "title": "=SUM(1,2) Espresso",
            "amount": "150.00",
            "transaction_date": today,
            "category_id": exp_cat["id"],
            "payment_method": "upi",
        },
    )
    assert upd.status_code == 200
    assert upd.get_json()["transaction"]["amount"] == 150.0

    # CSV export neutralizes leading '=' formula
    csv_res = api.get("/api/transactions/export")
    assert csv_res.status_code == 200
    rows = list(csv.DictReader(io.StringIO(csv_res.data.decode("utf-8"))))
    espresso_row = next(r for r in rows if "Espresso" in r["Title"])
    assert espresso_row["Title"].startswith("'=SUM")
    assert espresso_row["Amount"] == "-150.00"


def test_budgets_status_and_copy_previous(api):
    _register_user(api)
    cats = api.get("/api/categories").get_json()["categories"]
    groceries = next(c for c in cats if c["name"] == "Mess & Canteen")

    # Seed budget for previous month
    res_prev = api.post(
        "/api/budgets",
        json={"category_id": groceries["id"], "month_key": "2026-10", "monthly_limit": "200.00"},
    )
    assert res_prev.status_code == 201

    # Copy to 2026-11
    copied = api.post("/api/budgets/copy-previous", json={"month_key": "2026-11"})
    assert copied.status_code == 200
    assert copied.get_json()["copied"] == 1

    # Spend $170 (85% -> warning) then $50 more ($220 = 110% -> exceeded)
    api.post(
        "/api/transactions",
        json={
            "type": "expense",
            "title": "Market 1",
            "amount": "170.00",
            "transaction_date": "2026-11-05",
            "category_id": groceries["id"],
        },
    )
    b_warn = api.get("/api/budgets?month=2026-11").get_json()["budgets"][0]
    assert b_warn["status"] == "warning"
    assert b_warn["percent"] == 85.0

    api.post(
        "/api/transactions",
        json={
            "type": "expense",
            "title": "Market 2",
            "amount": "50.00",
            "transaction_date": "2026-11-12",
            "category_id": groceries["id"],
        },
    )
    b_over = api.get("/api/budgets?month=2026-11").get_json()["budgets"][0]
    assert b_over["status"] == "exceeded"
    assert b_over["remaining"] == -20.0


def test_user_data_isolation(api):
    _register_user(api, name="Alice", email="alice@example.com")
    cats_a = api.get("/api/categories").get_json()["categories"]
    exp_a = next(c for c in cats_a if c["type"] == "expense")
    tx_a = api.post(
        "/api/transactions",
        json={
            "type": "expense",
            "title": "Alice Secret Expense",
            "amount": "99.00",
            "transaction_date": date.today().isoformat(),
            "category_id": exp_a["id"],
        },
    ).get_json()["transaction"]

    # Sign out and sign in as Bob
    api.post("/api/auth/logout")
    _register_user(api, name="Bob", email="bob@example.com")

    assert api.get(f"/api/transactions/{tx_a['id']}").status_code == 404
    assert api.delete(f"/api/transactions/{tx_a['id']}").status_code == 404
    assert api.get("/api/transactions").get_json()["summary"]["count"] == 0


def test_demo_account_and_overview_analytics(api):
    res = api.post("/api/auth/demo", json={})
    assert res.status_code == 200
    assert res.get_json()["user"]["is_demo"] is True
    assert res.get_json()["user"]["currency"] == "INR"

    ov = api.get("/api/analytics/overview")
    assert ov.status_code == 200
    data = ov.get_json()
    assert len(data["trend"]) == 6
    assert data["kpis"]["monthly_income"] > 0
    assert data["kpis"]["monthly_expense"] > 0
    assert len(data["expense_breakdown"]) > 0
    assert len(data["budget_watch"]) > 0
