"""AI REST endpoints (Gemini Interactions API + transparent local fallback)."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from backend.ai_service import (
    AiServiceError,
    answer_budget_question,
    generate_spending_insights,
    is_gemini_configured,
    parse_transaction_text,
)
from backend.auth import get_current_user, login_required
from backend.database import get_session
from backend.models import Budget, Category, Transaction
from backend.routes.budget_routes import _compute_budget_status
from backend.validators import ValidationError, month_bounds, parse_month_key, require_str

ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")


def _build_anonymized_snapshot(db, user_id: int, currency: str, month_key: str) -> dict[str, Any]:
    """Build a compact, PII-free financial snapshot for the selected month."""
    start, end = month_bounds(month_key)
    txs = (
        db.execute(
            select(Transaction)
            .options(joinedload(Transaction.category))
            .where(
                Transaction.user_id == user_id,
                Transaction.transaction_date >= start,
                Transaction.transaction_date <= end,
            )
            .order_by(Transaction.transaction_date.desc())
        )
        .scalars()
        .unique()
        .all()
    )

    income = Decimal("0.00")
    expense = Decimal("0.00")
    cat_exp: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    cat_names: dict[int, str] = {}
    recent_titles: list[dict[str, Any]] = []

    for tx in txs:
        amt = Decimal(str(tx.amount))
        if tx.category is not None:
            cat_names[tx.category_id] = tx.category.name
        if tx.type == "income":
            income += amt
        else:
            expense += amt
            cat_exp[tx.category_id] += amt
        if len(recent_titles) < 10:
            recent_titles.append(
                {
                    "title": tx.title,
                    "type": tx.type,
                    "category": tx.category.name if tx.category else "Other",
                    "amount": float(amt),
                    "payment_method": tx.payment_method,
                    "date": tx.transaction_date.isoformat(),
                }
            )

    breakdown = []
    for cat_id, val in sorted(cat_exp.items(), key=lambda kv: kv[1], reverse=True):
        pct = float((val / expense) * Decimal("100")) if expense > 0 else 0.0
        breakdown.append(
            {
                "name": cat_names.get(cat_id, "Other"),
                "amount": float(val.quantize(Decimal("0.01"))),
                "percent": round(pct, 1),
            }
        )

    budgets = (
        db.execute(
            select(Budget)
            .options(joinedload(Budget.category))
            .where(Budget.user_id == user_id, Budget.month_key == month_key)
        )
        .scalars()
        .unique()
        .all()
    )
    budget_rows = []
    for b in budgets:
        spent = cat_exp.get(b.category_id, Decimal("0.00"))
        limit_val = Decimal(str(b.monthly_limit))
        pct, status = _compute_budget_status(spent, limit_val)
        budget_rows.append(
            {
                "category_name": b.category.name if b.category else "Category",
                "monthly_limit": float(limit_val.quantize(Decimal("0.01"))),
                "spent": float(spent.quantize(Decimal("0.01"))),
                "remaining": float((limit_val - spent).quantize(Decimal("0.01"))),
                "percent": pct,
                "status": status,
            }
        )
    budget_rows.sort(key=lambda item: item["percent"], reverse=True)

    net = income - expense
    savings_rate = round(float((net / income) * Decimal("100")), 1) if income > 0 else 0.0

    return {
        "month": month_key,
        "currency": currency,
        "monthly_income": float(income.quantize(Decimal("0.01"))),
        "monthly_expense": float(expense.quantize(Decimal("0.01"))),
        "monthly_net": float(net.quantize(Decimal("0.01"))),
        "savings_rate": savings_rate,
        "expense_breakdown": breakdown,
        "budgets": budget_rows,
        "recent_transactions": recent_titles,
    }


@ai_bp.get("/status")
@login_required
def ai_status():
    configured = is_gemini_configured(current_app.config)
    require_gemini = bool(current_app.config.get("AI_REQUIRE_GEMINI", False))
    return jsonify(
        {
            "gemini_configured": configured,
            "model": current_app.config.get("GEMINI_MODEL", "gemini-4-hydrogen"),
            "require_gemini": require_gemini,
            "active_mode": "gemini" if configured else ("unavailable" if require_gemini else "local_fallback"),
        }
    )


@ai_bp.post("/parse-expense")
@login_required
def parse_expense():
    user = get_current_user()
    assert user is not None
    data = request.get_json(silent=True) or {}
    try:
        text = require_str(data, "text", "Expense description", min_len=3, max_len=300)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_session()
    cats = (
        db.execute(select(Category).where(Category.user_id == user.id))
        .scalars()
        .all()
    )
    if not cats:
        return jsonify({"error": "Please create at least one category first."}), 400

    cat_dicts = [{"id": c.id, "name": c.name, "type": c.type} for c in cats]
    try:
        parsed, mode, warning = parse_transaction_text(
            current_app.config,
            text=text,
            categories=cat_dicts,
            currency=user.currency,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except AiServiceError as exc:
        return jsonify({"error": str(exc)}), 503

    return jsonify({"transaction": parsed, "mode": mode, "warning": warning})


@ai_bp.post("/insights")
@login_required
def spending_insights():
    user = get_current_user()
    assert user is not None
    data = request.get_json(silent=True) or {}
    try:
        month_key = parse_month_key(data.get("month"))
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_session()
    snapshot = _build_anonymized_snapshot(db, user.id, user.currency, month_key)
    try:
        insights, mode, warning = generate_spending_insights(
            current_app.config,
            snapshot=snapshot,
        )
    except AiServiceError as exc:
        return jsonify({"error": str(exc)}), 503

    return jsonify({"month": month_key, "insights": insights, "mode": mode, "warning": warning})


@ai_bp.post("/chat")
@login_required
def budget_chat():
    user = get_current_user()
    assert user is not None
    data = request.get_json(silent=True) or {}
    try:
        question = require_str(data, "message", "Message", min_len=2, max_len=500)
        month_key = parse_month_key(data.get("month"))
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    raw_history = data.get("history")
    history: list[dict[str, str]] = []
    if isinstance(raw_history, list):
        for item in raw_history[-6:]:
            if isinstance(item, dict) and item.get("role") in {"user", "assistant"}:
                content = str(item.get("content", "")).strip()
                if content:
                    history.append({"role": item["role"], "content": content[:400]})

    db = get_session()
    snapshot = _build_anonymized_snapshot(db, user.id, user.currency, month_key)
    try:
        reply, mode, warning = answer_budget_question(
            current_app.config,
            question=question,
            history=history,
            snapshot=snapshot,
        )
    except AiServiceError as exc:
        return jsonify({"error": str(exc)}), 503

    return jsonify({"reply": reply, "month": month_key, "mode": mode, "warning": warning})
