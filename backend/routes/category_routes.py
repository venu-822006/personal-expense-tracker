"""Category CRUD endpoints scoped to the authenticated user."""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.auth import get_current_user, login_required
from backend.database import get_session
from backend.models import Category, Transaction
from backend.validators import (
    ValidationError,
    require_str,
    validate_hex_color,
    validate_icon,
    validate_tx_type,
)

categories_bp = Blueprint("categories", __name__, url_prefix="/api/categories")


@categories_bp.get("")
@login_required
def list_categories():
    user = get_current_user()
    assert user is not None
    db = get_session()

    tx_type_filter = request.args.get("type", "").strip().lower()
    if tx_type_filter:
        try:
            tx_type_filter = validate_tx_type(tx_type_filter)
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400

    counts_stmt = (
        select(Transaction.category_id, func.count(Transaction.id))
        .where(Transaction.user_id == user.id)
        .group_by(Transaction.category_id)
    )
    tx_counts = {cat_id: count for cat_id, count in db.execute(counts_stmt).all()}

    stmt = select(Category).where(Category.user_id == user.id)
    if tx_type_filter:
        stmt = stmt.where(Category.type == tx_type_filter)
    stmt = stmt.order_by(Category.type.asc(), Category.name.asc())

    rows = db.execute(stmt).scalars().all()
    return jsonify(
        {
            "categories": [
                cat.to_dict(transaction_count=int(tx_counts.get(cat.id, 0))) for cat in rows
            ]
        }
    )


@categories_bp.post("")
@login_required
def create_category():
    user = get_current_user()
    assert user is not None
    data = request.get_json(silent=True) or {}

    try:
        name = require_str(data, "name", "Category name", min_len=2, max_len=50)
        cat_type = validate_tx_type(data.get("type"))
        color = validate_hex_color(data.get("color", "#0F766E"))
        icon = validate_icon(data.get("icon", "tag"))
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_session()
    dup = db.execute(
        select(Category).where(
            Category.user_id == user.id,
            Category.type == cat_type,
            func.lower(Category.name) == name.lower(),
        )
    ).scalar_one_or_none()
    if dup is not None:
        return jsonify({"error": f"A {cat_type} category named '{name}' already exists."}), 409

    category = Category(user_id=user.id, name=name, type=cat_type, color=color, icon=icon)
    db.add(category)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return jsonify({"error": f"A {cat_type} category named '{name}' already exists."}), 409

    return jsonify({"category": category.to_dict(transaction_count=0)}), 201


@categories_bp.put("/<int:cat_id>")
@login_required
def update_category(cat_id: int):
    user = get_current_user()
    assert user is not None
    db = get_session()

    category = db.execute(
        select(Category).where(Category.id == cat_id, Category.user_id == user.id)
    ).scalar_one_or_none()
    if category is None:
        return jsonify({"error": "Category not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        name = require_str(data, "name", "Category name", min_len=2, max_len=50)
        color = validate_hex_color(data.get("color", category.color))
        icon = validate_icon(data.get("icon", category.icon))
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    dup = db.execute(
        select(Category).where(
            Category.user_id == user.id,
            Category.type == category.type,
            func.lower(Category.name) == name.lower(),
            Category.id != category.id,
        )
    ).scalar_one_or_none()
    if dup is not None:
        return jsonify(
            {"error": f"Another {category.type} category named '{name}' already exists."}
        ), 409

    category.name = name
    category.color = color
    category.icon = icon
    db.commit()

    count = (
        db.execute(
            select(func.count(Transaction.id)).where(
                Transaction.user_id == user.id, Transaction.category_id == category.id
            )
        ).scalar()
        or 0
    )
    return jsonify({"category": category.to_dict(transaction_count=int(count))})


@categories_bp.delete("/<int:cat_id>")
@login_required
def delete_category(cat_id: int):
    user = get_current_user()
    assert user is not None
    db = get_session()

    category = db.execute(
        select(Category).where(Category.id == cat_id, Category.user_id == user.id)
    ).scalar_one_or_none()
    if category is None:
        return jsonify({"error": "Category not found."}), 404

    tx_count = (
        db.execute(
            select(func.count(Transaction.id)).where(
                Transaction.user_id == user.id, Transaction.category_id == category.id
            )
        ).scalar()
        or 0
    )
    if tx_count > 0:
        return (
            jsonify(
                {
                    "error": (
                        f"Cannot delete '{category.name}' because {tx_count} transaction(s) "
                        "use it. Reassign or delete those transactions first."
                    )
                }
            ),
            409,
        )

    db.delete(category)
    db.commit()
    return jsonify({"ok": True})
