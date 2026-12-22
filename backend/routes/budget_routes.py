"""Monthly category budget endpoints."""

from __future__ import annotations

from decimal import Decimal

from flask import Blueprint, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from backend.auth import get_current_user, login_required
from backend.database import get_session
from backend.models import Budget, Category, Transaction
from backend.validators import (
    ValidationError,
    month_bounds,
    parse_month_key,
    shift_month_key,
    validate_amount,
)

budgets_bp = Blueprint("budgets", __name__, url_prefix="/api/budgets")


def _compute_budget_status(spent: Decimal, limit: Decimal) -> tuple[float, str]:
    pct = float((spent / limit) * Decimal("100")) if limit > 0 else 0.0
    if pct > 100:
        return round(pct, 1), "exceeded"
    if pct >= 80:
        return round(pct, 1), "warning"
    return round(pct, 1), "healthy"


@budgets_bp.get("")
@login_required
def list_budgets():
    user = get_current_user()
    assert user is not None
    db = get_session()

    try:
        month_key = parse_month_key(request.args.get("month"))
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    start, end = month_bounds(month_key)

    spent_rows = db.execute(
        select(Transaction.category_id, func.coalesce(func.sum(Transaction.amount), 0))
        .where(
            Transaction.user_id == user.id,
            Transaction.type == "expense",
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
        )
        .group_by(Transaction.category_id)
    ).all()
    spent_by_cat = {cat_id: Decimal(str(total)) for cat_id, total in spent_rows}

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

    items = []
    total_limit = Decimal("0.00")
    total_spent = Decimal("0.00")

    for budget in sorted(budgets, key=lambda b: b.category.name.lower() if b.category else ""):
        limit_val = Decimal(str(budget.monthly_limit))
        spent_val = spent_by_cat.get(budget.category_id, Decimal("0.00"))
        remaining = limit_val - spent_val
        pct, status = _compute_budget_status(spent_val, limit_val)

        total_limit += limit_val
        total_spent += spent_val

        items.append(
            {
                "id": budget.id,
                "category_id": budget.category_id,
                "category_name": budget.category.name if budget.category else "Category",
                "category_color": budget.category.color if budget.category else "#0F766E",
                "category_icon": budget.category.icon if budget.category else "tag",
                "month_key": budget.month_key,
                "monthly_limit": float(limit_val.quantize(Decimal("0.01"))),
                "spent": float(spent_val.quantize(Decimal("0.01"))),
                "remaining": float(remaining.quantize(Decimal("0.01"))),
                "percent": pct,
                "status": status,
            }
        )

    overall_pct, overall_status = _compute_budget_status(total_spent, total_limit)
    return jsonify(
        {
            "month": month_key,
            "budgets": items,
            "summary": {
                "total_limit": float(total_limit.quantize(Decimal("0.01"))),
                "total_spent": float(total_spent.quantize(Decimal("0.01"))),
                "total_remaining": float((total_limit - total_spent).quantize(Decimal("0.01"))),
                "percent": overall_pct,
                "status": overall_status,
                "count": len(items),
            },
        }
    )


@budgets_bp.post("")
@login_required
def upsert_budget():
    user = get_current_user()
    assert user is not None
    db = get_session()
    data = request.get_json(silent=True) or {}

    try:
        month_key = parse_month_key(data.get("month_key"))
        limit_val = validate_amount(data.get("monthly_limit"), "Monthly limit")
        category_id = int(data.get("category_id"))
    except (ValidationError, TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    category = db.execute(
        select(Category).where(Category.id == category_id, Category.user_id == user.id)
    ).scalar_one_or_none()
    if category is None:
        return jsonify({"error": "Category not found."}), 404
    if category.type != "expense":
        return jsonify({"error": "Budgets can only be set for expense categories."}), 400

    budget = db.execute(
        select(Budget).where(
            Budget.user_id == user.id,
            Budget.category_id == category.id,
            Budget.month_key == month_key,
        )
    ).scalar_one_or_none()

    created = False
    if budget is None:
        budget = Budget(
            user_id=user.id,
            category_id=category.id,
            month_key=month_key,
            monthly_limit=limit_val,
        )
        db.add(budget)
        created = True
    else:
        budget.monthly_limit = limit_val

    db.commit()
    return (
        jsonify(
            {
                "budget": {
                    "id": budget.id,
                    "category_id": budget.category_id,
                    "month_key": budget.month_key,
                    "monthly_limit": float(budget.monthly_limit),
                }
            }
        ),
        201 if created else 200,
    )


@budgets_bp.put("/<int:budget_id>")
@login_required
def update_budget(budget_id: int):
    user = get_current_user()
    assert user is not None
    db = get_session()

    budget = db.execute(
        select(Budget).where(Budget.id == budget_id, Budget.user_id == user.id)
    ).scalar_one_or_none()
    if budget is None:
        return jsonify({"error": "Budget not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        budget.monthly_limit = validate_amount(data.get("monthly_limit"), "Monthly limit")
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    db.commit()
    return jsonify(
        {
            "budget": {
                "id": budget.id,
                "category_id": budget.category_id,
                "month_key": budget.month_key,
                "monthly_limit": float(budget.monthly_limit),
            }
        }
    )


@budgets_bp.delete("/<int:budget_id>")
@login_required
def delete_budget(budget_id: int):
    user = get_current_user()
    assert user is not None
    db = get_session()

    budget = db.execute(
        select(Budget).where(Budget.id == budget_id, Budget.user_id == user.id)
    ).scalar_one_or_none()
    if budget is None:
        return jsonify({"error": "Budget not found."}), 404

    db.delete(budget)
    db.commit()
    return jsonify({"ok": True})


@budgets_bp.post("/copy-previous")
@login_required
def copy_previous_budgets():
    user = get_current_user()
    assert user is not None
    db = get_session()
    data = request.get_json(silent=True) or {}

    try:
        target_month = parse_month_key(data.get("month_key"))
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    prev_month = shift_month_key(target_month, -1)
    prev_budgets = (
        db.execute(
            select(Budget).where(Budget.user_id == user.id, Budget.month_key == prev_month)
        )
        .scalars()
        .all()
    )
    if not prev_budgets:
        return jsonify({"error": f"No budgets found for {prev_month} to copy."}), 404

    existing_cat_ids = set(
        db.execute(
            select(Budget.category_id).where(
                Budget.user_id == user.id, Budget.month_key == target_month
            )
        )
        .scalars()
        .all()
    )

    copied = 0
    for pb in prev_budgets:
        if pb.category_id not in existing_cat_ids:
            db.add(
                Budget(
                    user_id=user.id,
                    category_id=pb.category_id,
                    month_key=target_month,
                    monthly_limit=pb.monthly_limit,
                )
            )
            copied += 1

    db.commit()
    return jsonify({"ok": True, "copied": copied, "source_month": prev_month})
