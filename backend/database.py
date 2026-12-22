"""SQLAlchemy engine, scoped session lifecycle, schema setup, and seeding."""

from __future__ import annotations

import calendar
import os
import secrets
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import bcrypt
from flask import Flask
from sqlalchemy import Engine, create_engine, event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, scoped_session, sessionmaker

from backend.models import Base, Budget, Category, Transaction, User
from backend.validators import shift_month_key

_engine: Engine | None = None
_session_factory: scoped_session[Session] | None = None

DEFAULT_CATEGORIES: list[tuple[str, str, str, str]] = [
    # (name, type, color, icon)
    ("Mess & Canteen", "expense", "#E11D48", "utensils"),
    ("Hostel / PG", "expense", "#2563EB", "home"),
    ("Books & Stationery", "expense", "#D97706", "book"),
    ("Tuition & Fees", "expense", "#4F46E5", "briefcase"),
    ("Transport / Metro", "expense", "#7C3AED", "car"),
    ("Mobile & Wi-Fi", "expense", "#0891B2", "bolt"),
    ("Outings & Fun", "expense", "#DB2777", "film"),
    ("Health & Gym", "expense", "#059669", "heart"),
    ("Pocket Money", "income", "#0F766E", "gift"),
    ("Internship", "income", "#0284C7", "laptop"),
    ("Scholarship", "income", "#4F46E5", "trending-up"),
    ("Freelance", "income", "#EA580C", "tag"),
]

DEMO_EMAIL = "demo@ledgerflow.app"


def _resolve_sqlite_parent(uri: str) -> None:
    """Create parent directory for file-based SQLite URIs if explicitly configured."""
    url = make_url(uri)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        db_path = Path(url.database)
        if not db_path.is_absolute():
            db_path = Path(os.getcwd()) / db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)


def _enable_sqlite_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def init_engine(app: Flask) -> Engine:
    global _engine, _session_factory

    if _engine is not None:
        _engine.dispose()

    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    url = make_url(uri)
    backend = url.get_backend_name()

    engine_kwargs: dict[str, Any] = {"future": True}
    if backend == "sqlite":
        _resolve_sqlite_parent(uri)
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_recycle"] = 1800

    _engine = create_engine(uri, **engine_kwargs)
    if backend == "sqlite":
        event.listen(_engine, "connect", _enable_sqlite_foreign_keys)

    _session_factory = scoped_session(
        sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    )

    @app.teardown_appcontext
    def remove_session(_exception: BaseException | None = None) -> None:
        if _session_factory is not None:
            _session_factory.remove()

    if app.config.get("AUTO_CREATE_TABLES", True):
        Base.metadata.create_all(bind=_engine)

    return _engine


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("Database engine has not been initialized.")
    return _engine


def get_session() -> Session:
    if _session_factory is None:
        raise RuntimeError("Database session factory has not been initialized.")
    return _session_factory()


def check_database_health() -> tuple[bool, str, str | None]:
    """Return (is_healthy, dialect_name, error_message)."""
    try:
        engine = get_engine()
        dialect = engine.dialect.name
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, dialect, None
    except Exception as exc:
        dialect = _engine.dialect.name if _engine is not None else "unknown"
        return False, dialect, str(exc)


def seed_default_categories(db: Session, user_id: int) -> list[Category]:
    categories: list[Category] = []
    for name, cat_type, color, icon in DEFAULT_CATEGORIES:
        cat = Category(user_id=user_id, name=name, type=cat_type, color=color, icon=icon)
        db.add(cat)
        categories.append(cat)
    db.flush()
    return categories


def _safe_date(month_key: str, day: int) -> date:
    year_str, month_str = month_key.split("-")
    year, month = int(year_str), int(month_str)
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day, last_day))


def ensure_demo_user_and_data(db: Session, bcrypt_rounds: int = 12) -> User:
    """Create or retrieve the demo user with 6 months of realistic records."""
    user = db.execute(select(User).where(User.email == DEMO_EMAIL)).scalar_one_or_none()
    if user is not None:
        return user

    random_pw = secrets.token_urlsafe(32)
    pw_hash = bcrypt.hashpw(
        random_pw.encode("utf-8"), bcrypt.gensalt(rounds=bcrypt_rounds)
    ).decode("utf-8")

    user = User(
        name="Rohan Verma",
        email=DEMO_EMAIL,
        password_hash=pw_hash,
        currency="INR",
        is_demo=True,
    )
    db.add(user)
    db.flush()

    cats = seed_default_categories(db, user.id)
    cat_map = {(c.name, c.type): c.id for c in cats}

    today = date.today()
    current_month = today.strftime("%Y-%m")

    # Deterministic 6-month college student history in INR
    monthly_templates = [
        # (offset, pocket, intern, scholar, hostel, mess, books, fees, transport, wifi, outings, health)
        (-5, 11000, 4000, 0, 4500, 2350, 620, 1200, 640, 499, 780, 350),
        (-4, 11000, 4500, 2500, 4500, 2600, 880, 0, 720, 499, 960, 420),
        (-3, 11000, 3500, 0, 4500, 2450, 540, 1500, 610, 549, 820, 300),
        (-2, 12000, 6000, 0, 4500, 2850, 1150, 800, 840, 549, 1250, 500),
        (-1, 12000, 5500, 0, 4500, 2700, 680, 0, 780, 549, 1080, 450),
        (0, 12000, 5500, 2000, 4500, 2950, 840, 650, 710, 599, 1260, 400),
    ]

    for row in monthly_templates:
        (
            offset,
            pocket,
            intern,
            scholar,
            hostel,
            mess,
            books,
            fees,
            transport,
            wifi,
            outings,
            health,
        ) = row
        mk = shift_month_key(current_month, offset)
        entries = [
            ("income", "Pocket Money", "Monthly Family Allowance", pocket, 1, "upi", "Allowance from home"),
            ("income", "Internship", "Lab / Campus Stipend", intern, 10, "bank_transfer", "Part-time project stipend"),
            ("expense", "Hostel / PG", "PG Room Rent", hostel, 2, "upi", "Shared room monthly rent"),
            ("expense", "Mess & Canteen", "Monthly Mess Bill", round(mess * 0.62, 2), 4, "upi", "Hostel mess pass"),
            ("expense", "Mess & Canteen", "College Canteen & Chai", round(mess * 0.38, 2), 16, "upi", "Afternoon snacks & coffee"),
            ("expense", "Books & Stationery", "Lab Manuals & Printouts", books, 8, "cash", "Xerox notes & notebooks"),
            ("expense", "Transport / Metro", "Bus / Metro Pass", transport, 7, "upi", "Daily college commute"),
            ("expense", "Mobile & Wi-Fi", "5G Recharge & Hostel Wi-Fi", wifi, 12, "upi", "Monthly data plan"),
            ("expense", "Outings & Fun", "Movie & Friends Dinner", outings, 19, "upi", "Weekend hangout"),
            ("expense", "Health & Gym", "Campus Gym & Pharmacy", health, 15, "card", "Fitness & medical"),
        ]
        if scholar > 0:
            entries.append(
                ("income", "Scholarship", "Merit Scholarship Credit", scholar, 14, "bank_transfer", "Semester academic grant")
            )
        if fees > 0:
            entries.append(
                ("expense", "Tuition & Fees", "Exam / Workshop Fee", fees, 11, "bank_transfer", "Semester registration or seminar")
            )
        for tx_type, cat_name, title, amt, day, method, notes in entries:
            tx_date = _safe_date(mk, day)
            # Clamp current-month entries so none appear in the future
            if offset == 0 and tx_date > today:
                tx_date = max(_safe_date(mk, 1), today)
            db.add(
                Transaction(
                    user_id=user.id,
                    category_id=cat_map[(cat_name, tx_type)],
                    type=tx_type,
                    title=title,
                    amount=Decimal(str(amt)).quantize(Decimal("0.01")),
                    transaction_date=tx_date,
                    payment_method=method,
                    notes=notes,
                )
            )

    # Seed budgets for current & previous month showcasing healthy, warning, and over-budget states
    budget_specs = [
        ("Mess & Canteen", 3200.00),      # ~92% (amber watch)
        ("Outings & Fun", 1100.00),       # ~115% (crimson over)
        ("Books & Stationery", 1000.00),  # ~84% (amber watch)
        ("Transport / Metro", 1000.00),   # ~71% (teal healthy)
        ("Mobile & Wi-Fi", 800.00),       # ~75% (teal healthy)
        ("Health & Gym", 650.00),         # ~62% (teal healthy)
    ]
    for mk in (shift_month_key(current_month, -1), current_month):
        for cat_name, limit_val in budget_specs:
            db.add(
                Budget(
                    user_id=user.id,
                    category_id=cat_map[(cat_name, "expense")],
                    month_key=mk,
                    monthly_limit=Decimal(str(limit_val)).quantize(Decimal("0.01")),
                )
            )

    db.commit()
    return user
