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
    ("Food & Dining", "expense", "#E11D48", "utensils"),
    ("Groceries", "expense", "#D97706", "shopping-cart"),
    ("Housing", "expense", "#2563EB", "home"),
    ("Transport", "expense", "#7C3AED", "car"),
    ("Utilities", "expense", "#0891B2", "bolt"),
    ("Health", "expense", "#059669", "heart"),
    ("Entertainment", "expense", "#DB2777", "film"),
    ("Shopping", "expense", "#EA580C", "bag"),
    ("Salary", "income", "#0F766E", "briefcase"),
    ("Freelance", "income", "#0284C7", "laptop"),
    ("Investments", "income", "#4F46E5", "trending-up"),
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
        name="Alex Rivera",
        email=DEMO_EMAIL,
        password_hash=pw_hash,
        currency="USD",
        is_demo=True,
    )
    db.add(user)
    db.flush()

    cats = seed_default_categories(db, user.id)
    cat_map = {(c.name, c.type): c.id for c in cats}

    today = date.today()
    current_month = today.strftime("%Y-%m")

    # Deterministic 6-month history so charts always look rich and realistic
    monthly_templates = [
        # (offset_from_current, salary, freelance, inv, rent, groceries, dining, transport, utils, health, ent, shop)
        (-5, 5200, 650, 120, 1650, 440, 260, 145, 138, 65, 95, 210),
        (-4, 5200, 900, 145, 1650, 475, 310, 160, 144, 120, 115, 280),
        (-3, 5200, 450, 130, 1650, 430, 240, 130, 152, 55, 85, 195),
        (-2, 5400, 1100, 165, 1650, 510, 345, 175, 149, 80, 135, 360),
        (-1, 5400, 750, 190, 1650, 490, 295, 155, 136, 95, 110, 245),
        (0, 5400, 820, 175, 1650, 465, 325, 148, 141, 72, 168, 220),
    ]

    for row in monthly_templates:
        (
            offset,
            salary,
            freelance,
            invest,
            rent,
            groceries,
            dining,
            transport,
            utils,
            health,
            ent,
            shop,
        ) = row
        mk = shift_month_key(current_month, offset)
        entries = [
            ("income", "Salary", "Monthly Paycheck", salary, 1, "bank_transfer", "Primary salary deposit"),
            ("income", "Freelance", "UI Consulting Retainer", freelance, 12, "bank_transfer", "Product design sprint"),
            ("income", "Investments", "Dividend Payout", invest, 18, "bank_transfer", "Index fund quarterly/monthly yield"),
            ("expense", "Housing", "Apartment Rent", rent, 2, "bank_transfer", "Monthly lease payment"),
            ("expense", "Groceries", "Fresh Market Run", round(groceries * 0.55, 2), 6, "card", "Produce, dairy & staples"),
            ("expense", "Groceries", "Supermarket Restock", round(groceries * 0.45, 2), 19, "card", "Household essentials"),
            ("expense", "Food & Dining", "Bistro Dinner", round(dining * 0.52, 2), 8, "card", "Dinner with friends"),
            ("expense", "Food & Dining", "Cafe & Lunch Spots", round(dining * 0.48, 2), 16, "upi", "Weekday coffee & lunches"),
            ("expense", "Transport", "Metro Pass & Rideshare", transport, 10, "card", "Commute and transit pass"),
            ("expense", "Utilities", "Electric & Fiber Internet", utils, 14, "bank_transfer", "Auto-pay utilities"),
            ("expense", "Health", "Pharmacy & Fitness", health, 15, "card", "Gym membership & wellness"),
            ("expense", "Entertainment", "Streaming & Cinema", ent, 21, "card", "Subscriptions and weekend movie"),
            ("expense", "Shopping", "Workwear & Accessories", shop, 23, "card", "Seasonal order"),
        ]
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
        ("Groceries", 550.00),       # ~85% (amber watch)
        ("Food & Dining", 300.00),   # ~108% (crimson over)
        ("Transport", 220.00),       # ~67% (teal healthy)
        ("Entertainment", 150.00),   # ~112% (crimson over)
        ("Shopping", 350.00),        # ~63% (teal healthy)
        ("Utilities", 180.00),       # ~78% (teal healthy)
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
