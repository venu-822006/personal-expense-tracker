"""Pytest fixtures supporting both MySQL CI and local in-memory SQLite."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import create_app  # noqa: E402
from backend.database import get_engine  # noqa: E402
from backend.models import Base  # noqa: E402


@pytest.fixture()
def app():
    test_db_url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not test_db_url:
        test_db_url = "sqlite:///:memory:"

    flask_app = create_app(
        {
            "TESTING": True,
            "DEBUG": False,
            "SECRET_KEY": "pytest-secret-key-not-for-production",
            "SQLALCHEMY_DATABASE_URI": test_db_url,
            "AUTO_CREATE_TABLES": True,
            "BCRYPT_ROUNDS": 4,
            "ENABLE_DEMO_ACCOUNT": True,
            "CSRF_ENABLED": True,
        }
    )

    engine = get_engine()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    yield flask_app

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def client(app):
    return app.test_client()


class ApiHelper:
    """Thin client wrapper that automatically tracks the session CSRF token."""

    def __init__(self, client):
        self.client = client
        self.csrf_token = ""
        self.refresh_csrf()

    def refresh_csrf(self) -> str:
        res = self.client.get("/api/auth/csrf")
        self.csrf_token = res.get_json()["csrf_token"]
        return self.csrf_token

    def _headers(self, extra=None):
        headers = {"X-CSRF-Token": self.csrf_token}
        if extra:
            headers.update(extra)
        return headers

    def get(self, path, **kwargs):
        return self.client.get(path, **kwargs)

    def post(self, path, json=None, **kwargs):
        res = self.client.post(path, json=json, headers=self._headers(kwargs.pop("headers", None)), **kwargs)
        data = res.get_json(silent=True) or {}
        if "csrf_token" in data:
            self.csrf_token = data["csrf_token"]
        return res

    def put(self, path, json=None, **kwargs):
        return self.client.put(path, json=json, headers=self._headers(kwargs.pop("headers", None)), **kwargs)

    def patch(self, path, json=None, **kwargs):
        return self.client.patch(path, json=json, headers=self._headers(kwargs.pop("headers", None)), **kwargs)

    def delete(self, path, **kwargs):
        return self.client.delete(path, headers=self._headers(kwargs.pop("headers", None)), **kwargs)


@pytest.fixture()
def api(client):
    return ApiHelper(client)
