"""Flask application factory for LedgerFlow Personal Expense Tracker."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from backend.auth import get_or_create_csrf_token, verify_csrf_token
from backend.config import Config
from backend.database import check_database_health, init_engine
from backend.routes.ai_routes import ai_bp
from backend.routes.analytics_routes import analytics_bp
from backend.routes.auth_routes import auth_bp
from backend.routes.budget_routes import budgets_bp
from backend.routes.category_routes import categories_bp
from backend.routes.transaction_routes import transactions_bp

ROOT_DIR = Path(__file__).resolve().parent.parent
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def create_app(config_overrides: dict[str, Any] | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(ROOT_DIR / "templates"),
        static_folder=str(ROOT_DIR / "static"),
    )
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    cors_origins = app.config.get("CORS_ORIGINS") or []
    if cors_origins:
        CORS(app, resources={r"/api/*": {"origins": cors_origins}}, supports_credentials=True)

    init_engine(app)

    # Register blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(categories_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(budgets_bp)
    app.register_blueprint(analytics_bp)

    @app.before_request
    def enforce_csrf() -> Any:
        if not app.config.get("CSRF_ENABLED", True):
            return None
        if request.method in SAFE_METHODS:
            return None
        if not request.path.startswith("/api/"):
            return None
        if not verify_csrf_token():
            return jsonify({"error": "Invalid or missing CSRF token. Refresh and retry."}), 403
        return None

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/api/health")
    def health():
        healthy, dialect, err = check_database_health()
        status_code = 200 if healthy else 503
        payload: dict[str, Any] = {
            "status": "ok" if healthy else "error",
            "database": dialect,
            "connected": healthy,
        }
        if err and app.debug:
            payload["detail"] = err
        return jsonify(payload), status_code

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        if request.path.startswith("/api/"):
            return jsonify({"error": exc.description or exc.name}), exc.code or 500
        return exc

    @app.errorhandler(Exception)
    def handle_unexpected_exception(exc: Exception):
        app.logger.exception("Unhandled server error: %s", exc)
        if request.path.startswith("/api/"):
            return jsonify({"error": "An unexpected server error occurred."}), 500
        return "Internal Server Error", 500

    @app.get("/")
    def index():
        return render_template("index.html", csrf_token=get_or_create_csrf_token())

    return app
