"""Authentication and user profile endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request, session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.auth import (
    get_current_user,
    get_or_create_csrf_token,
    hash_password,
    login_required,
    verify_password,
)
from backend.database import ensure_demo_user_and_data, get_session, seed_default_categories
from backend.models import User
from backend.validators import (
    ValidationError,
    require_str,
    validate_currency,
    validate_email,
    validate_password,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _establish_session(user_id: int) -> str:
    """Clear old session state to prevent fixation, then log in user."""
    session.clear()
    session.permanent = True
    session["user_id"] = user_id
    return get_or_create_csrf_token()


@auth_bp.get("/csrf")
def csrf_token():
    return jsonify({"csrf_token": get_or_create_csrf_token()})


@auth_bp.get("/me")
def me():
    user = get_current_user()
    return jsonify(
        {
            "authenticated": user is not None,
            "user": user.to_dict() if user else None,
            "csrf_token": get_or_create_csrf_token(),
            "demo_enabled": bool(current_app.config.get("ENABLE_DEMO_ACCOUNT", True)),
        }
    )


@auth_bp.post("/register")
def register():
    data = request.get_json(silent=True) or {}
    try:
        name = require_str(data, "name", "Name", min_len=2, max_len=80)
        email = validate_email(require_str(data, "email", "Email", min_len=5, max_len=160))
        password = validate_password(data.get("password"))
        currency = validate_currency(data.get("currency", "INR"))
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_session()
    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing is not None:
        return jsonify({"error": "An account with this email already exists."}), 409

    user = User(
        name=name,
        email=email,
        password_hash=hash_password(password),
        currency=currency,
        is_demo=False,
    )
    db.add(user)
    try:
        db.flush()
        seed_default_categories(db, user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        return jsonify({"error": "An account with this email already exists."}), 409

    csrf = _establish_session(user.id)
    return jsonify({"user": user.to_dict(), "csrf_token": csrf}), 201


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    try:
        email = validate_email(require_str(data, "email", "Email", min_len=5, max_len=160))
        password = data.get("password")
        if not isinstance(password, str) or not password:
            raise ValidationError("Password is required.")
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_session()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None or user.is_demo or not verify_password(password, user.password_hash):
        return jsonify({"error": "Invalid email or password."}), 401

    csrf = _establish_session(user.id)
    return jsonify({"user": user.to_dict(), "csrf_token": csrf})


@auth_bp.post("/demo")
def demo_login():
    if not current_app.config.get("ENABLE_DEMO_ACCOUNT", True):
        return jsonify({"error": "Demo account is disabled on this server."}), 403

    db = get_session()
    rounds = int(current_app.config.get("BCRYPT_ROUNDS", 12))
    user = ensure_demo_user_and_data(db, bcrypt_rounds=rounds)
    csrf = _establish_session(user.id)
    return jsonify({"user": user.to_dict(), "csrf_token": csrf})


@auth_bp.post("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True, "csrf_token": get_or_create_csrf_token()})


@auth_bp.patch("/profile")
@login_required
def update_profile():
    user = get_current_user()
    assert user is not None
    data = request.get_json(silent=True) or {}

    try:
        if "name" in data:
            user.name = require_str(data, "name", "Name", min_len=2, max_len=80)
        if "currency" in data:
            user.currency = validate_currency(data.get("currency"))
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_session()
    db.commit()
    return jsonify({"user": user.to_dict()})
