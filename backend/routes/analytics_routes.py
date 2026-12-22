"""Dashboard analytics and reporting endpoints."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from flask import Blueprint, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from backend.auth import get_current_user, login_required
from backend.database import get_session
from backend.models import Budget, Category, Transaction
from backend.routes.budget_routes import _compute_budget_status
from backend.validators import (
    ValidationError,
    month_bounds,
    parse_month_key,
    shift_month_key,
)

analytics_bp = Blueprint("analytics", __name__, url_prefix="/api/analytics")

MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _short_month_label(month_key: str) -> str:
    year_s, month_s = month_key.split("-")
    return f"{MONTH_LABELS[int(month_s) - 1]} '{year_s[2:]}"


def _pct_delta(current: Decimal, previous: Decimal) -> float | None:
    if previous == 0:
        return None
    return round(float(((current - previous) / previous) * Decimal("100")), 1)


@analytics_bp.get("/overview")
@login_required
def overview():
    user = get_current_user()
    assert user is not None
    db = get_session()

    try:
        month_key = parse_month_key(request.args.get("month"))
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    prev_month_key = shift_month_key(month_key, -1)
    first_trend_month = shift_month_key(month_key, -5)
    trend_start, _ = month_bounds(first_trend_month)
    cur_start, cur_end = month_bounds(month_key)

    # All-time net balance via exact SQL SUM
    all_time_rows = db.execute(
        select(Transaction.type, func.coalesce(func.sum(Transaction.amount), 0))
        .where(Transaction.user_id == user.id)
        .group_by(Transaction.type)
    ).all()
    all_income = Decimal("0.00")
    all_expense = Decimal("0.00")
    for tx_type, total in all_time_rows:
        if tx_type == "income":
            all_income += Decimal(str(total))
        else:
            all_expense += Decimal(str(total))

    # Dialect-agnostic 6-month trend aggregation in Python using Decimal
    trend_keys = [shift_month_key(month_key, offset) for offset in range(-5, 1)]
    trend_income: dict[str, Decimal] = {k: Decimal("0.00") for k in trend_keys}
    trend_expense: dict[str, Decimal] = {k: Decimal("0.00") for k in trend_keys}
    cat_expense_totals: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    cat_income_totals: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    cat_meta: dict[int, dict[str, str]] = {}

    tx_rows = (
        db.execute(
            select(Transaction)
            .options(joinedload(Transaction.category))
            .where(
                Transaction.user_id == user.id,
                Transaction.transaction_date >= trend_start,
                Transaction.transaction_date <= cur_end,
            )
        )
        .scalars()
        .unique()
        .all()
    )

    for tx in tx_rows:
        mk = tx.transaction_date.strftime("%Y-%m")
        amt = Decimal(str(tx.amount))
        if mk in trend_income:
            if tx.type == "income":
                trend_income[mk] += amt
            else:
                trend_expense[mk] += amt
        if mk == month_key:
            cat = tx.category
            if cat is not None:
                cat_meta[cat.id] = {"name": cat.name, "color": cat.color, "icon": cat.icon}
            if tx.type == "expense":
                cat_expense_totals[tx.category_id] += amt
            else:
                cat_income_totals[tx.category_id] += amt

    cur_income = trend_income[month_key]
    cur_expense = trend_expense[month_key]
    cur_net = cur_income - cur_expense
    prev_income = trend_income[prev_month_key]
    prev_expense = trend_expense[prev_month_key]
    prev_net = prev_income - prev_expense

    savings_rate = (
        round(float((cur_net / cur_income) * Decimal("100")), 1) if cur_income > 0 else 0.0
    )

    def _build_breakdown(totals: dict[int, Decimal], grand_total: Decimal) -> list[dict]:
        rows = []
        for cat_id, val in sorted(totals.items(), key=lambda kv: kv[1], reverse=True):
            meta = cat_meta.get(cat_id, {"name": "Other", "color": "#64748B", "icon": "tag"})
            pct = float((val / grand_total) * Decimal("100")) if grand_total > 0 else 0.0
            rows.append(
                {
                    "category_id": cat_id,
                    "name": meta["name"],
                    "color": meta["color"],
                    "icon": meta["icon"],
                    "amount": float(val.quantize(Decimal("0.01"))),
                    "percent": round(pct, 1),
                }
            )
        return rows

    trend = [
        {
            "month": mk,
            "label": _short_month_label(mk),
            "income": float(trend_income[mk].quantize(Decimal("0.01"))),
            "expense": float(trend_expense[mk].quantize(Decimal("0.01"))),
            "net": float((trend_income[mk] - trend_expense[mk]).quantize(Decimal("0.01"))),
        }
        for mk in trend_keys
    ]

    # Budget watch for selected month (sorted by highest % used first)
    budgets = (
        db.execute(
            select(Budget)
            .options(joinedload(Budget.category))
            .where(Budget.user_id == user.id, Budget.month_key == month_key)
        )
        .scalars()
        .unique()
        .all()
    )
    budget_watch = []
    for b in budgets:
        spent = cat_expense_totals.get(b.category_id, Decimal("0.00"))
        limit_val = Decimal(str(b.monthly_limit))
        pct, status = _compute_budget_status(spent, limit_val)
        budget_watch.append(
            {
                "id": b.id,
                "category_id": b.category_id,
                "category_name": b.category.name if b.category else "Category",
                "category_color": b.category.color if b.category else "#0F766E",
                "category_icon": b.category.icon if b.category else "tag",
                "spent": float(spent.quantize(Decimal("0.01"))),
                "monthly_limit": float(limit_val.quantize(Decimal("0.01"))),
                "remaining": float((limit_val - spent).quantize(Decimal("0.01"))),
                "percent": pct,
                "status": status,
            }
        )
    budget_watch.sort(key=lambda item: item["percent"], reverse=True)

    # Recent transactions for the selected month (or latest overall if none in month)
    recent_txs = (
        db.execute(
            select(Transaction)
            .options(joinedload(Transaction.category))
            .where(
                Transaction.user_id == user.id,
                Transaction.transaction_date >= cur_start,
                Transaction.transaction_date <= cur_end,
            )
            .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
            .limit(6)
        )
        .scalars()
        .unique()
        .all()
    )

    return jsonify(
        {
            "month": month_key,
            "current_month": date.today().strftime("%Y-%m"),
            "kpis": {
                "total_balance": float((all_income - all_expense).quantize(Decimal("0.01"))),
                "monthly_income": float(cur_income.quantize(Decimal("0.01"))),
                "monthly_expense": float(cur_expense.quantize(Decimal("0.01"))),
                "monthly_net": float(cur_net.quantize(Decimal("0.01"))),
                "savings_rate": savings_rate,
                "income_delta_pct": _pct_delta(cur_income, prev_income),
                "expense_delta_pct": _pct_delta(cur_expense, prev_expense),
                "net_delta_pct": _pct_delta(cur_net, prev_net),
            },
            "trend": trend,
            "expense_breakdown": _build_breakdown(cat_expense_totals, cur_expense),
            "income_breakdown": _build_breakdown(cat_income_totals, cur_income),
            "budget_watch": budget_watch[:5],
            "recent_transactions": [tx.to_dict() for tx in recent_txs],
        }
    )
