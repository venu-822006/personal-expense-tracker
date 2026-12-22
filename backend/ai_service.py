"""AI service powered by Google Gemini (Interactions API) with transparent local fallback.

Features:
1. Natural-language expense/income parsing (structured JSON output).
2. Personalized monthly spending coach insights (structured JSON output).
3. Context-aware budget assistant Q&A over the user's aggregated ledger data.

Privacy:
- Sends `store=False` on Gemini calls so personal financial prompts are not retained.
- Sends only anonymized aggregate totals, category names, and budgets (no emails/passwords).
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Structured Output Schemas (used with Gemini response_format + validation)
# ---------------------------------------------------------------------------


class ParsedTransaction(BaseModel):
    type: Literal["expense", "income"] = Field(description="Whether money went out (expense) or came in (income).")
    title: str = Field(description="Concise 2-6 word title for the transaction.")
    amount: float = Field(gt=0, description="Positive numeric amount without currency symbol.")
    category_name: str = Field(description="Exact matching category name from the user's available categories.")
    transaction_date: str = Field(description="Date in YYYY-MM-DD format.")
    payment_method: Literal["upi", "card", "cash", "bank_transfer", "other"] = Field(
        description="Payment method inferred from the text."
    )
    notes: str = Field(default="", description="Brief optional context extracted from the input.")


class SpendingInsights(BaseModel):
    headline: str = Field(description="One concise sentence summarizing this month's financial health.")
    health_score: int = Field(ge=0, le=100, description="Financial discipline score from 0 to 100.")
    highlights: list[str] = Field(description="2 to 3 crisp positive or neutral observations with exact figures.")
    alerts: list[str] = Field(description="0 to 3 budget overrun or spending warning bullets.")
    tips: list[str] = Field(description="3 practical, student-friendly saving tips tied to actual spending.")


class AiServiceError(RuntimeError):
    """Raised when Gemini is required or fails unexpectedly."""


# ---------------------------------------------------------------------------
# Gemini Client Helper (google-genai >= 3.8.0 Interactions API)
# ---------------------------------------------------------------------------


def _gemini_key(config: dict[str, Any]) -> str:
    return str(config.get("GEMINI_API_KEY", "") or "").strip()


def _gemini_model(config: dict[str, Any]) -> str:
    return str(config.get("GEMINI_MODEL", "gemini-4-hydrogen") or "gemini-4-hydrogen").strip()


def is_gemini_configured(config: dict[str, Any]) -> bool:
    return bool(_gemini_key(config))


def _create_gemini_client(config: dict[str, Any]):
    from google import genai  # lazy import keeps local fallback lightweight

    api_key = _gemini_key(config)
    return genai.Client(api_key=api_key, http_options={"timeout": 30_000})


def _call_gemini_structured(
    config: dict[str, Any],
    *,
    system_instruction: str,
    user_prompt: str,
    schema_cls: type[BaseModel],
) -> BaseModel:
    client = _create_gemini_client(config)
    interaction = client.interactions.create(
        model=_gemini_model(config),
        system_instruction=system_instruction,
        input=user_prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": schema_cls.model_json_schema(),
        },
        store=False,
    )
    if not interaction.output_text:
        raise AiServiceError("Gemini returned an empty response.")
    return schema_cls.model_validate_json(interaction.output_text)


def _call_gemini_text(
    config: dict[str, Any],
    *,
    system_instruction: str,
    user_prompt: str,
) -> str:
    client = _create_gemini_client(config)
    interaction = client.interactions.create(
        model=_gemini_model(config),
        system_instruction=system_instruction,
        input=user_prompt,
        store=False,
    )
    if not interaction.output_text:
        raise AiServiceError("Gemini returned an empty response.")
    return interaction.output_text.strip()


def _format_inr_or_cur(amount: float, currency: str) -> str:
    if currency == "INR":
        return f"₹{amount:,.2f}"
    symbols = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "CAD": "CA$", "AUD": "A$"}
    sym = symbols.get(currency, f"{currency} ")
    return f"{sym}{amount:,.2f}"


def _match_category(categories: list[dict[str, Any]], tx_type: str, requested_name: str) -> dict[str, Any]:
    typed = [c for c in categories if c["type"] == tx_type]
    if not typed:
        return categories[0]
    req = (requested_name or "").strip().lower()
    for c in typed:
        if c["name"].lower() == req:
            return c
    for c in typed:
        if req and (req in c["name"].lower() or c["name"].lower() in req):
            return c
    return typed[0]


# ---------------------------------------------------------------------------
# Feature 1: Natural-Language Transaction Parser
# ---------------------------------------------------------------------------


_KEYWORD_CATEGORIES: list[tuple[str, str, tuple[str, ...]]] = [
    ("income", "Scholarship", ("scholarship", "grant", "merit", "award", "fellowship")),
    ("income", "Internship", ("stipend", "internship", "part-time", "part time", "lab pay", "salary")),
    ("income", "Pocket Money", ("pocket money", "allowance", "parents", "mom", "dad", "home", "family")),
    ("income", "Freelance", ("freelance", "client", "project payment", "commission", "gig", "refund")),
    ("expense", "Hostel / PG", ("hostel", "pg ", "pg rent", "room rent", "rent", "landlord", "deposit")),
    ("expense", "Mess & Canteen", ("mess", "canteen", "chai", "coffee", "tea", "lunch", "dinner", "breakfast", "food", "zomato", "swiggy", "samosa", "maggi", "biryani", "snack", "pizza", "burger")),
    ("expense", "Books & Stationery", ("book", "manual", "notebook", "stationery", "pen", "xerox", "printout", "photocopy", "notes", "textbook", "binder")),
    ("expense", "Tuition & Fees", ("tuition", "exam fee", "semester fee", "workshop", "seminar", "registration", "course", "udemy", "coursera", "lab fee", "college fee")),
    ("expense", "Transport / Metro", ("metro", "bus", "auto", "cab", "uber", "ola", "rapido", "train", "petrol", "fuel", "pass", "commute", "ticket")),
    ("expense", "Mobile & Wi-Fi", ("wifi", "wi-fi", "recharge", "5g", "4g", "jio", "airtel", "vi ", "broadband", "data plan", "internet", "mobile bill")),
    ("expense", "Outings & Fun", ("movie", "cinema", "outing", "hangout", "netflix", "spotify", "game", "concert", "trip", "party", "mall", "bowling")),
    ("expense", "Health & Gym", ("gym", "pharmacy", "medicine", "doctor", "clinic", "hospital", "tablet", "fitness", "protein", "health")),
]

_INCOME_VERBS = ("got ", "received", "credited", "earned", "income", "refund", "stipend", "scholarship", "allowance", "pocket money")


def _local_parse_transaction(text: str, categories: list[dict[str, Any]]) -> dict[str, Any]:
    raw = text.strip()
    lower = f" {raw.lower()} "

    # Extract ISO date first and remove it before scanning for the monetary amount
    today = date.today()
    tx_date = today
    text_for_amount = raw
    iso_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", raw)
    if iso_match:
        try:
            tx_date = date.fromisoformat(iso_match.group(1))
            text_for_amount = raw.replace(iso_match.group(0), " ")
        except ValueError:
            tx_date = today
    elif "day before yesterday" in lower:
        tx_date = today - timedelta(days=2)
    elif "yesterday" in lower:
        tx_date = today - timedelta(days=1)

    # Extract amount (supports 1,250.50 / ₹120 / rs 450 / 2.5k)
    amount_match = re.search(
        r"(?:₹|rs\.?|inr|\$|€|£)?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(k)?\b",
        text_for_amount,
        flags=re.IGNORECASE,
    )
    if not amount_match:
        raise ValueError("Could not detect an amount. Try e.g. 'Spent 120 at canteen on UPI'.")

    num_str = amount_match.group(1).replace(",", "")
    amount = float(num_str)
    if amount_match.group(2):
        amount *= 1000.0
    if amount <= 0 or amount > 99999999.99:
        raise ValueError("Detected amount must be greater than zero.")

    # Infer type & category
    tx_type: str = "income" if any(verb in lower for verb in _INCOME_VERBS) else "expense"
    matched_name = ""
    for cat_type, cat_name, keywords in _KEYWORD_CATEGORIES:
        if any(kw in lower for kw in keywords):
            tx_type = cat_type
            matched_name = cat_name
            break

    cat = _match_category(categories, tx_type, matched_name)

    # Infer payment method
    if any(k in lower for k in ("upi", "gpay", "google pay", "phonepe", "paytm", "bhim", "qr")):
        payment_method = "upi"
    elif any(k in lower for k in ("bank transfer", "neft", "imps", "rtgs", "net banking", "account")):
        payment_method = "bank_transfer"
    elif any(k in lower for k in ("cash", "notes", "coins")):
        payment_method = "cash"
    elif any(k in lower for k in ("card", "debit", "credit", "pos", "swipe")):
        payment_method = "card"
    else:
        payment_method = "upi" if tx_type == "expense" else "bank_transfer"

    # Build clean concise title
    cleaned = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", raw)
    cleaned = re.sub(r"(?:₹|rs\.?|inr|\$|€|£)?\s*\d[\d,]*(?:\.\d{1,2})?\s*k?\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\b(spent|paid|bought|got|received|earned|credited|yesterday|today|day before yesterday|via|using|through|with|by|on|at|for|in|from|upi|gpay|phonepe|paytm|cash|card|debit|credit|bank transfer|neft|imps|rs\.?|inr)\b",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.-")
    title = cleaned[:1].upper() + cleaned[1:] if len(cleaned) >= 2 else f"{cat['name']} entry"
    title = title[:120]

    return {
        "type": tx_type,
        "title": title,
        "amount": round(amount, 2),
        "category_id": cat["id"],
        "category_name": cat["name"],
        "transaction_date": tx_date.isoformat(),
        "payment_method": payment_method,
        "notes": f"Parsed from: {raw[:180]}",
    }


def parse_transaction_text(
    config: dict[str, Any],
    *,
    text: str,
    categories: list[dict[str, Any]],
    currency: str,
) -> tuple[dict[str, Any], str, str | None]:
    """Return (parsed_dict, mode, warning_or_none)."""
    require_gemini = bool(config.get("AI_REQUIRE_GEMINI", False))
    gemini_ready = is_gemini_configured(config)

    if gemini_ready:
        cat_list_desc = "\n".join(f"- [{c['type']}] {c['name']}" for c in categories)
        today_iso = date.today().isoformat()
        system_instruction = (
            "You are a precise expense parser inside a college student expense tracker. "
            "Extract a single transaction from the user's natural-language text. "
            "Always pick `category_name` verbatim from the provided list matching the chosen `type`. "
            f"Today's date is {today_iso}. Default currency is {currency}."
        )
        prompt = f"Available categories:\n{cat_list_desc}\n\nUser entry: {text.strip()}"
        try:
            parsed = _call_gemini_structured(
                config,
                system_instruction=system_instruction,
                user_prompt=prompt,
                schema_cls=ParsedTransaction,
            )
            assert isinstance(parsed, ParsedTransaction)
            cat = _match_category(categories, parsed.type, parsed.category_name)
            try:
                tx_date = date.fromisoformat(parsed.transaction_date).isoformat()
            except ValueError:
                tx_date = today_iso
            return (
                {
                    "type": parsed.type,
                    "title": parsed.title.strip()[:120] or f"{cat['name']} entry",
                    "amount": round(float(parsed.amount), 2),
                    "category_id": cat["id"],
                    "category_name": cat["name"],
                    "transaction_date": tx_date,
                    "payment_method": parsed.payment_method,
                    "notes": parsed.notes.strip()[:300],
                },
                "gemini",
                None,
            )
        except Exception as exc:
            logger.warning("Gemini parse failed; falling back if allowed: %s", exc)
            if require_gemini:
                raise AiServiceError(f"Gemini AI request failed: {exc}") from exc
            local = _local_parse_transaction(text, categories)
            return local, "local_fallback", "Gemini API unavailable; parsed with local smart rules."

    if require_gemini:
        raise AiServiceError("GEMINI_API_KEY is not configured on the server.")

    return _local_parse_transaction(text, categories), "local_fallback", None


# ---------------------------------------------------------------------------
# Feature 2: Monthly Spending Coach Insights
# ---------------------------------------------------------------------------


def _local_generate_insights(snapshot: dict[str, Any]) -> dict[str, Any]:
    cur = snapshot["currency"]
    inc = float(snapshot["monthly_income"])
    exp = float(snapshot["monthly_expense"])
    net = inc - exp
    rate = float(snapshot["savings_rate"])
    breakdown = snapshot.get("expense_breakdown") or []
    budgets = snapshot.get("budgets") or []

    over_budgets = [b for b in budgets if b["status"] == "exceeded"]
    warn_budgets = [b for b in budgets if b["status"] == "warning"]

    score = 55
    if inc > 0:
        if rate >= 35:
            score += 30
        elif rate >= 20:
            score += 20
        elif rate >= 10:
            score += 10
        elif rate < 0:
            score -= 25
    score -= len(over_budgets) * 10
    score -= len(warn_budgets) * 4
    score = max(15, min(98, score))

    if inc == 0 and exp == 0:
        return {
            "headline": f"No transactions logged for {snapshot['month']} yet — start adding entries to unlock insights.",
            "health_score": 50,
            "highlights": ["Use the AI Quick-Add bar above to log expenses in seconds (e.g. 'Spent 80 on canteen chai via UPI')."],
            "alerts": [],
            "tips": [
                "Set monthly limits for Mess & Canteen, Outings & Fun, and Books & Stationery.",
                "Record pocket money or stipend on the 1st of the month so your savings rate tracks accurately.",
                "Tag UPI vs cash payments to see where small daily spends leak.",
            ],
        }

    headline = (
        f"Strong month — you saved {rate:.1f}% ({_format_inr_or_cur(net, cur)}) in {snapshot['month']}."
        if net >= 0
        else f"Spending exceeded income by {_format_inr_or_cur(abs(net), cur)} in {snapshot['month']}."
    )

    highlights = [
        f"Income was {_format_inr_or_cur(inc, cur)} against expenses of {_format_inr_or_cur(exp, cur)} (savings rate: {rate:.1f}%)."
    ]
    if breakdown:
        top = breakdown[0]
        highlights.append(
            f"Largest spend category: {top['name']} at {_format_inr_or_cur(top['amount'], cur)} ({top['percent']}% of total)."
        )
    if len(breakdown) >= 2:
        second = breakdown[1]
        highlights.append(
            f"Second biggest expense: {second['name']} at {_format_inr_or_cur(second['amount'], cur)} ({second['percent']}%)."
        )

    alerts = []
    for b in over_budgets[:3]:
        over = b["spent"] - b["monthly_limit"]
        alerts.append(
            f"{b['category_name']} is over budget by {_format_inr_or_cur(over, cur)} ({b['percent']}% of {_format_inr_or_cur(b['monthly_limit'], cur)})."
        )
    for b in warn_budgets[:2]:
        if len(alerts) < 3:
            alerts.append(
                f"{b['category_name']} is nearing its limit at {b['percent']}% used ({_format_inr_or_cur(b['remaining'], cur)} left)."
            )

    tips = []
    if over_budgets:
        target = over_budgets[0]
        save_goal = max(200.0, round((target["spent"] - target["monthly_limit"]) * 1.1, -1))
        tips.append(
            f"Cap {target['category_name']} for the rest of the month to reclaim ~{_format_inr_or_cur(save_goal, cur)}."
        )
    if any("canteen" in c["name"].lower() or "mess" in c["name"].lower() or "food" in c["name"].lower() for c in breakdown[:3]):
        tips.append("Pre-plan hostel mess meals and limit extra canteen/delivery orders to save ₹500–₹1,200/month.")
    tips.append("Keep a separate ₹1,000–₹2,000 buffer for exam fees, lab printouts, or sudden travel.")
    tips.append("Review small UPI transactions weekly — ₹60/day adds up to ₹1,800 over 30 days.")

    return {
        "headline": headline,
        "health_score": score,
        "highlights": highlights[:3],
        "alerts": alerts[:3],
        "tips": tips[:3],
    }


def generate_spending_insights(
    config: dict[str, Any],
    *,
    snapshot: dict[str, Any],
) -> tuple[dict[str, Any], str, str | None]:
    require_gemini = bool(config.get("AI_REQUIRE_GEMINI", False))
    if is_gemini_configured(config):
        system_instruction = (
            "You are a supportive, concise personal finance coach for an Indian college student. "
            "Analyze the provided JSON financial snapshot and return structured insights. "
            "Always cite exact numbers from the snapshot; do not invent transactions or balances. "
            f"Format money with the currency code {snapshot['currency']} (use ₹ for INR)."
        )
        prompt = f"Monthly financial snapshot (anonymized):\n{json.dumps(snapshot, indent=2)}"
        try:
            res = _call_gemini_structured(
                config,
                system_instruction=system_instruction,
                user_prompt=prompt,
                schema_cls=SpendingInsights,
            )
            assert isinstance(res, SpendingInsights)
            return res.model_dump(), "gemini", None
        except Exception as exc:
            logger.warning("Gemini insights failed; falling back if allowed: %s", exc)
            if require_gemini:
                raise AiServiceError(f"Gemini AI request failed: {exc}") from exc
            return _local_generate_insights(snapshot), "local_fallback", "Gemini API unavailable; generated with local analytics."

    if require_gemini:
        raise AiServiceError("GEMINI_API_KEY is not configured on the server.")
    return _local_generate_insights(snapshot), "local_fallback", None


# ---------------------------------------------------------------------------
# Feature 3: Context-Aware Budget Assistant Chat
# ---------------------------------------------------------------------------


def _local_chat_reply(question: str, snapshot: dict[str, Any]) -> str:
    q = question.lower()
    cur = snapshot["currency"]
    inc = float(snapshot["monthly_income"])
    exp = float(snapshot["monthly_expense"])
    net = inc - exp
    rate = float(snapshot["savings_rate"])
    breakdown = snapshot.get("expense_breakdown") or []
    budgets = snapshot.get("budgets") or []
    over = [b for b in budgets if b["status"] == "exceeded"]
    warn = [b for b in budgets if b["status"] == "warning"]

    if any(w in q for w in ("most", "highest", "top", "biggest", "where")):
        if not breakdown:
            return f"You haven't recorded any expenses in {snapshot['month']} yet."
        top = breakdown[:3]
        lines = [f"- {c['name']}: {_format_inr_or_cur(c['amount'], cur)} ({c['percent']}%)" for c in top]
        return f"Your top spending categories in {snapshot['month']}:\n" + "\n".join(lines)

    if any(w in q for w in ("over budget", "budget", "limit", "exceed", "alert")):
        if not budgets:
            return f"No budgets are set for {snapshot['month']} yet. Visit the Budgets tab to set limits!"
        parts = []
        if over:
            parts.append(
                "Over budget: "
                + ", ".join(
                    f"{b['category_name']} ({_format_inr_or_cur(b['spent'], cur)} / {_format_inr_or_cur(b['monthly_limit'], cur)})"
                    for b in over
                )
            )
        if warn:
            parts.append(
                "Close to limit: "
                + ", ".join(f"{b['category_name']} ({b['percent']}%)" for b in warn)
            )
        if not parts:
            return f"Great job! All {len(budgets)} budgets in {snapshot['month']} are currently on track."
        return "\n".join(parts)

    if any(w in q for w in ("save", "cut", "reduce", "tip", "advice")):
        if not breakdown:
            return "Log a few days of spending first and I can pinpoint exact savings opportunities."
        discretionary = [
            c for c in breakdown
            if any(k in c["name"].lower() for k in ("outing", "fun", "mess", "canteen", "food", "shop", "entertain"))
        ]
        target = discretionary[0] if discretionary else breakdown[0]
        trim = round(target["amount"] * 0.25, -1)
        return (
            f"In {snapshot['month']}, you've saved {_format_inr_or_cur(net, cur)} ({rate:.1f}% savings rate).\n"
            f"- Trimming 25% from {target['name']} ({_format_inr_or_cur(target['amount'], cur)}) saves about {_format_inr_or_cur(trim, cur)}.\n"
            f"- Checking your daily small UPI spends usually uncovers another ₹400–₹800/month."
        )

    # Category lookup (e.g. "hostel + mess total?")
    matched_cats = [
        c for c in breakdown
        if any(word in q for word in re.findall(r"[a-z]+", c["name"].lower()) if len(word) >= 3)
    ]
    if matched_cats:
        total = sum(float(c["amount"]) for c in matched_cats)
        lines = [f"- {c['name']}: {_format_inr_or_cur(c['amount'], cur)}" for c in matched_cats]
        return "\n".join(lines) + f"\nCombined total: {_format_inr_or_cur(total, cur)}."

    return (
        f"Snapshot for {snapshot['month']}:\n"
        f"- Income: {_format_inr_or_cur(inc, cur)}\n"
        f"- Expenses: {_format_inr_or_cur(exp, cur)}\n"
        f"- Net saved: {_format_inr_or_cur(net, cur)} ({rate:.1f}%)\n"
        f"- Budgets over limit: {len(over)}\n"
        "Ask about top categories, budget alerts, saving tips, or specific categories like 'hostel + mess'."
    )


def answer_budget_question(
    config: dict[str, Any],
    *,
    question: str,
    history: list[dict[str, str]],
    snapshot: dict[str, Any],
) -> tuple[str, str, str | None]:
    require_gemini = bool(config.get("AI_REQUIRE_GEMINI", False))
    if is_gemini_configured(config):
        system_instruction = (
            "You are LedgerFlow AI, a concise and practical financial assistant for an Indian college student. "
            "Answer using ONLY the provided financial snapshot (never invent numbers). "
            f"Format currency as {snapshot['currency']} (use ₹ for INR). Keep replies crisp (under 140 words)."
        )
        history_block = "\n".join(
            f"{msg['role'].upper()}: {msg['content'][:400]}"
            for msg in history[-6:]
            if msg.get("role") in {"user", "assistant"} and msg.get("content")
        )
        prompt = (
            f"Financial Snapshot:\n{json.dumps(snapshot, indent=2)}\n\n"
            + (f"Recent Conversation:\n{history_block}\n\n" if history_block else "")
            + f"User Question: {question.strip()}"
        )
        try:
            reply = _call_gemini_text(
                config,
                system_instruction=system_instruction,
                user_prompt=prompt,
            )
            return reply, "gemini", None
        except Exception as exc:
            logger.warning("Gemini chat failed; falling back if allowed: %s", exc)
            if require_gemini:
                raise AiServiceError(f"Gemini AI request failed: {exc}") from exc
            return _local_chat_reply(question, snapshot), "local_fallback", "Gemini API unavailable; answered using local analytics."

    if require_gemini:
        raise AiServiceError("GEMINI_API_KEY is not configured on the server.")
    return _local_chat_reply(question, snapshot), "local_fallback", None
