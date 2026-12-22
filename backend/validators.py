"""Input validation, normalization, and formatting helpers."""

from __future__ import annotations

import calendar
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

ALLOWED_CURRENCIES = {"USD", "EUR", "GBP", "INR", "JPY", "CAD", "AUD"}
ALLOWED_TX_TYPES = {"expense", "income"}
ALLOWED_PAYMENT_METHODS = {"card", "cash", "bank_transfer", "upi", "other"}
ALLOWED_ICONS = {
    "utensils",
    "shopping-cart",
    "home",
    "car",
    "bolt",
    "heart",
    "film",
    "bag",
    "plane",
    "book",
    "briefcase",
    "laptop",
    "trending-up",
    "gift",
    "tag",
    "coffee",
}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
MONTH_KEY_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
MAX_AMOUNT = Decimal("99999999.99")
TWO_PLACES = Decimal("0.01")


class ValidationError(ValueError):
    """Raised when user input fails validation."""


def require_str(
    data: dict[str, Any],
    field: str,
    label: str,
    min_len: int = 1,
    max_len: int = 120,
) -> str:
    raw = data.get(field)
    if not isinstance(raw, str):
        raise ValidationError(f"{label} is required.")
    value = raw.strip()
    if len(value) < min_len:
        raise ValidationError(f"{label} must be at least {min_len} character(s).")
    if len(value) > max_len:
        raise ValidationError(f"{label} cannot exceed {max_len} characters.")
    return value


def optional_str(data: dict[str, Any], field: str, label: str, max_len: int = 1000) -> str:
    raw = data.get(field)
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValidationError(f"{label} must be text.")
    value = raw.strip()
    if len(value) > max_len:
        raise ValidationError(f"{label} cannot exceed {max_len} characters.")
    return value


def validate_email(email: str) -> str:
    normalized = email.strip().lower()
    if not normalized or len(normalized) > 160 or not EMAIL_RE.match(normalized):
        raise ValidationError("Please enter a valid email address.")
    return normalized


def validate_password(password: Any) -> str:
    if not isinstance(password, str):
        raise ValidationError("Password is required.")
    if len(password) < 8:
        raise ValidationError("Password must be at least 8 characters long.")
    if len(password.encode("utf-8")) > 72:
        raise ValidationError("Password cannot exceed 72 bytes.")
    return password


def validate_currency(currency: Any) -> str:
    if not isinstance(currency, str):
        raise ValidationError("Currency code must be a string.")
    code = currency.strip().upper()
    if code not in ALLOWED_CURRENCIES:
        raise ValidationError(
            f"Unsupported currency '{code}'. Allowed: {', '.join(sorted(ALLOWED_CURRENCIES))}."
        )
    return code


def validate_tx_type(tx_type: Any) -> str:
    if not isinstance(tx_type, str):
        raise ValidationError("Type must be 'expense' or 'income'.")
    value = tx_type.strip().lower()
    if value not in ALLOWED_TX_TYPES:
        raise ValidationError("Type must be 'expense' or 'income'.")
    return value


def validate_payment_method(method: Any) -> str:
    if method is None or method == "":
        return "card"
    if not isinstance(method, str):
        raise ValidationError("Invalid payment method.")
    value = method.strip().lower()
    if value not in ALLOWED_PAYMENT_METHODS:
        raise ValidationError(
            f"Invalid payment method. Allowed: {', '.join(sorted(ALLOWED_PAYMENT_METHODS))}."
        )
    return value


def validate_hex_color(color: Any) -> str:
    if not isinstance(color, str):
        raise ValidationError("Color must be a hex value like #0F766E.")
    value = color.strip().upper()
    if not HEX_COLOR_RE.match(value):
        raise ValidationError("Color must be a valid 6-digit hex code like #0F766E.")
    return value


def validate_icon(icon: Any) -> str:
    if icon is None or icon == "":
        return "tag"
    if not isinstance(icon, str):
        raise ValidationError("Invalid icon name.")
    value = icon.strip().lower()
    if value not in ALLOWED_ICONS:
        raise ValidationError("Unsupported icon selection.")
    return value


def validate_amount(raw: Any, label: str = "Amount") -> Decimal:
    if raw is None or raw == "" or isinstance(raw, bool):
        raise ValidationError(f"{label} is required.")
    try:
        dec = Decimal(str(raw)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError(f"{label} must be a valid number.") from exc
    if not dec.is_finite() or dec <= 0:
        raise ValidationError(f"{label} must be greater than zero.")
    if dec > MAX_AMOUNT:
        raise ValidationError(f"{label} cannot exceed {MAX_AMOUNT:,.2f}.")
    return dec


def parse_iso_date(raw: Any, label: str = "Date") -> date:
    if not isinstance(raw, str):
        raise ValidationError(f"{label} must be in YYYY-MM-DD format.")
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ValidationError(f"{label} must be a valid YYYY-MM-DD date.") from exc


def parse_month_key(raw: str | None) -> str:
    if not raw:
        return date.today().strftime("%Y-%m")
    value = raw.strip()
    if not MONTH_KEY_RE.match(value):
        raise ValidationError("Month must be in YYYY-MM format.")
    return value


def month_bounds(month_key: str) -> tuple[date, date]:
    year_str, month_str = month_key.split("-")
    year, month = int(year_str), int(month_str)
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def shift_month_key(month_key: str, offset: int) -> str:
    year_str, month_str = month_key.split("-")
    year, month = int(year_str), int(month_str)
    total = (year * 12 + (month - 1)) + offset
    new_year, new_month_idx = divmod(total, 12)
    return f"{new_year:04d}-{new_month_idx + 1:02d}"


def sanitize_csv_cell(value: Any) -> str:
    """Protect exported CSV cells from spreadsheet formula injection."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text
