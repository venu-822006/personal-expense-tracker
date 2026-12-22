"""Transaction CRUD, filtering, pagination, and safe CSV export endpoints."""

from __future__ import annotations

import csv
import io
from decimal import Decimal

from flask import Blueprint, Response, jsonify, request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload

from backend.auth import get_current_user, login_required
from backend.database import get_session
from backend.models import Category, Transaction
from backend.validators import (
    ValidationError,
    month_bounds,
    optional_str,
    parse_iso_date,
    parse_month_key,
    require_str,
    sanitize_csv_cell,
    validate_amount,
    validate_payment_method,
    validate_tx_type,
)

transactions_bp = Blueprint("transactions", __name__, url_prefix="/api/transactions")

SORT_MAP = {
    "date_desc": (Transaction.transaction_date.desc(), Transaction.id.desc()),
    "date_asc": (Transaction.transaction_date.asc(), Transaction.id.asc()),
    "amount_desc": (Transaction.amount.desc(), Transaction.transaction_date.desc()),
    "amount_asc": (Transaction.amount.asc(), Transaction.transaction_date.desc()),
}


def _apply_filters(stmt, user_id: int):
    """Apply validated query-string filters to a Transaction SELECT statement."""
    stmt = stmt.where(Transaction.user_id == user_id)

    tx_type = request.args.get("type", "").strip().lower()
    if tx_type and tx_type != "all":
        stmt = stmt.where(Transaction.type == validate_tx_type(tx_type))

    category_id_raw = request.args.get("category_id", "").strip()
    if category_id_raw:
        try:
            cat_id = int(category_id_raw)
        except ValueError as exc:
            raise ValidationError("Category filter must be a valid ID.") from exc
        stmt = stmt.where(Transaction.category_id == cat_id)

    payment_method = request.args.get("payment_method", "").strip().lower()
    if payment_method and payment_method != "all":
        stmt = stmt.where(Transaction.payment_method == validate_payment_method(payment_method))

    month_raw = request.args.get("month", "").strip()
    if month_raw:
        mk = parse_month_key(month_raw)
        start, end = month_bounds(mk)
        stmt = stmt.where(
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
        )

    date_from = request.args.get("date_from", "").strip()
    if date_from:
        stmt = stmt.where(Transaction.transaction_date >= parse_iso_date(date_from, "Start date"))

    date_to = request.args.get("date_to", "").strip()
    if date_to:
        stmt = stmt.where(Transaction.transaction_date <= parse_iso_date(date_to, "End date"))

    search = request.args.get("search", "").strip()
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        stmt = stmt.where(
            or_(
                Transaction.title.ilike(pattern, escape="\\"),
                Transaction.notes.ilike(pattern, escape="\\"),
            )
        )

    return stmt


@transactions_bp.get("")
@login_required
def list_transactions():
    user = get_current_user()
    assert user is not None
    db = get_session()

    try:
        base_stmt = _apply_filters(select(Transaction), user.id)
        sort_key = request.args.get("sort", "date_desc").strip().lower()
        order_clauses = SORT_MAP.get(sort_key, SORT_MAP["date_desc"])
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(5, int(request.args.get("per_page", 15))))
    except (ValidationError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    # Summary totals across all filtered rows
    filtered_subq = base_stmt.subquery()
    totals_stmt = select(
        filtered_subq.c.type,
        func.coalesce(func.sum(filtered_subq.c.amount), 0),
        func.count(filtered_subq.c.id),
    ).group_by(filtered_subq.c.type)

    income_total = Decimal("0.00")
    expense_total = Decimal("0.00")
    total_count = 0
    for tx_type, subtotal, count in db.execute(totals_stmt).all():
        amount_dec = Decimal(str(subtotal))
        total_count += int(count)
        if tx_type == "income":
            income_total += amount_dec
        else:
            expense_total += amount_dec

    total_pages = max(1, (total_count + per_page - 1) // per_page)
    page = min(page, total_pages)

    items_stmt = (
        base_stmt.options(joinedload(Transaction.category))
        .order_by(*order_clauses)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    items = db.execute(items_stmt).scalars().unique().all()

    return jsonify(
        {
            "transactions": [tx.to_dict() for tx in items],
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": total_count,
                "total_pages": total_pages,
            },
            "summary": {
                "income": float(income_total.quantize(Decimal("0.01"))),
                "expense": float(expense_total.quantize(Decimal("0.01"))),
                "net": float((income_total - expense_total).quantize(Decimal("0.01"))),
                "count": total_count,
            },
        }
    )


@transactions_bp.get("/export")
@login_required
def export_csv():
    user = get_current_user()
    assert user is not None
    db = get_session()

    try:
        stmt = _apply_filters(select(Transaction), user.id)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    items = (
        db.execute(
            stmt.options(joinedload(Transaction.category)).order_by(
                Transaction.transaction_date.desc(), Transaction.id.desc()
            )
        )
        .scalars()
        .unique()
        .all()
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["Date", "Type", "Title", "Category", "Amount", "Currency", "Payment Method", "Notes"]
    )
    for tx in items:
        signed_amount = f"{tx.amount:.2f}" if tx.type == "income" else f"-{tx.amount:.2f}"
        writer.writerow(
            [
                tx.transaction_date.isoformat(),
                tx.type,
                sanitize_csv_cell(tx.title),
                sanitize_csv_cell(tx.category.name if tx.category else ""),
                signed_amount,
                user.currency,
                tx.payment_method,
                sanitize_csv_cell(tx.notes or ""),
            ]
        )

    csv_data = buffer.getvalue()
    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="ledgerflow-transactions.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@transactions_bp.get("/<int:tx_id>")
@login_required
def get_transaction(tx_id: int):
    user = get_current_user()
    assert user is not None
    db = get_session()

    tx = db.execute(
        select(Transaction)
        .options(joinedload(Transaction.category))
        .where(Transaction.id == tx_id, Transaction.user_id == user.id)
    ).scalar_one_or_none()
    if tx is None:
        return jsonify({"error": "Transaction not found."}), 404
    return jsonify({"transaction": tx.to_dict()})


def _validate_transaction_payload(db, user_id: int, data: dict) -> dict:
    tx_type = validate_tx_type(data.get("type"))
    title = require_str(data, "title", "Title", min_len=2, max_len=120)
    amount = validate_amount(data.get("amount"), "Amount")
    tx_date = parse_iso_date(data.get("transaction_date"), "Transaction date")
    payment_method = validate_payment_method(data.get("payment_method", "card"))
    notes = optional_str(data, "notes", "Notes", max_len=1000)

    cat_id_raw = data.get("category_id")
    try:
        category_id = int(cat_id_raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError("Please select a valid category.") from exc

    category = db.execute(
        select(Category).where(Category.id == category_id, Category.user_id == user_id)
    ).scalar_one_or_none()
    if category is None:
        raise ValidationError("Selected category was not found.")
    if category.type != tx_type:
        raise ValidationError(
            f"Selected category '{category.name}' is for {category.type}, not {tx_type}."
        )

    return {
        "type": tx_type,
        "title": title,
        "amount": amount,
        "transaction_date": tx_date,
        "payment_method": payment_method,
        "notes": notes or None,
        "category_id": category.id,
        "category": category,
    }


@transactions_bp.post("")
@login_required
def create_transaction():
    user = get_current_user()
    assert user is not None
    db = get_session()
    data = request.get_json(silent=True) or {}

    try:
        parsed = _validate_transaction_payload(db, user.id, data)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    category = parsed.pop("category")
    tx = Transaction(user_id=user.id, **parsed)
    tx.category = category
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return jsonify({"transaction": tx.to_dict()}), 201


@transactions_bp.put("/<int:tx_id>")
@login_required
def update_transaction(tx_id: int):
    user = get_current_user()
    assert user is not None
    db = get_session()

    tx = db.execute(
        select(Transaction)
        .options(joinedload(Transaction.category))
        .where(Transaction.id == tx_id, Transaction.user_id == user.id)
    ).scalar_one_or_none()
    if tx is None:
        return jsonify({"error": "Transaction not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        parsed = _validate_transaction_payload(db, user.id, data)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    category = parsed.pop("category")
    for field, value in parsed.items():
        setattr(tx, field, value)
    tx.category = category
    db.commit()
    db.refresh(tx)
    return jsonify({"transaction": tx.to_dict()})


@transactions_bp.delete("/<int:tx_id>")
@login_required
def delete_transaction(tx_id: int):
    user = get_current_user()
    assert user is not None
    db = get_session()

    tx = db.execute(
        select(Transaction).where(Transaction.id == tx_id, Transaction.user_id == user.id)
    ).scalar_one_or_none()
    if tx is None:
        return jsonify({"error": "Transaction not found."}), 404

    db.delete(tx)
    db.commit()
    return jsonify({"ok": True})
