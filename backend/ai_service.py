"""Google Gemini AI service using the official google-genai Interactions API.

Features:
1. Natural-language expense/income parsing (structured JSON output).
2. Personalized monthly spending coach insights (structured JSON output).
3. Context-aware budget assistant Q&A over the user's anonymized ledger snapshot.

Privacy:
- Sends `store=False` so personal financial prompts are not retained server-side.
- Sends only anonymized aggregate totals, categories, and budgets (no emails/passwords).
"""

from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ParsedTransaction(BaseModel):
    type: Literal["expense", "income"] = Field(
        description="Whether money went out (expense) or came in (income)."
    )
    title: str = Field(description="Concise 2-6 word title for the transaction.")
    amount: float = Field(gt=0, description="Positive numeric amount without currency symbol.")
    category_name: str = Field(
        description="Exact matching category name from the user's available categories."
    )
    transaction_date: str = Field(description="Date in YYYY-MM-DD format.")
    payment_method: Literal["upi", "card", "cash", "bank_transfer", "other"] = Field(
        description="Payment method inferred from the text."
    )
    notes: str = Field(default="", description="Brief optional context extracted from the input.")


class SpendingInsights(BaseModel):
    headline: str = Field(description="One concise sentence summarizing this month's financial health.")
    health_score: int = Field(ge=0, le=100, description="Financial discipline score from 0 to 100.")
    highlights: list[str] = Field(
        description="2 to 3 crisp observations citing exact figures from the snapshot."
    )
    alerts: list[str] = Field(description="0 to 3 budget overrun or spending warning bullets.")
    tips: list[str] = Field(
        description="3 practical, college-student saving tips tied to actual spending."
    )


class AiServiceError(RuntimeError):
    """Raised when GEMINI_API_KEY is missing or a Gemini request fails."""


def _gemini_key(config: dict[str, Any]) -> str:
    return str(config.get("GEMINI_API_KEY", "") or "").strip()


def _gemini_model(config: dict[str, Any]) -> str:
    return (
        str(config.get("GEMINI_MODEL", "gemini-3.5-flash-lite") or "gemini-3.5-flash-lite").strip()
    )


def is_gemini_configured(config: dict[str, Any]) -> bool:
    return bool(_gemini_key(config))


def _create_gemini_client(config: dict[str, Any]):
    from google import genai

    return genai.Client(api_key=_gemini_key(config), http_options={"timeout": 45_000})


def _require_key(config: dict[str, Any]) -> None:
    if not is_gemini_configured(config):
        raise AiServiceError("GEMINI_API_KEY is not configured. Add it to .env and restart.")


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


def _match_category(
    categories: list[dict[str, Any]], tx_type: str, requested_name: str
) -> dict[str, Any]:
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


def parse_transaction_text(
    config: dict[str, Any],
    *,
    text: str,
    categories: list[dict[str, Any]],
    currency: str,
) -> dict[str, Any]:
    _require_key(config)
    cat_list_desc = "\n".join(f"- [{c['type']}] {c['name']}" for c in categories)
    today_iso = date.today().isoformat()
    system_instruction = (
        "You are a precise expense parser inside a college student expense tracker. "
        "Extract a single transaction from the user's natural-language entry. "
        "Always pick `category_name` verbatim from the provided list matching `type`. "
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
    except AiServiceError:
        raise
    except Exception as exc:
        logger.warning("Gemini parse error: %s", exc)
        raise AiServiceError(f"Gemini AI could not parse that entry: {exc}") from exc

    assert isinstance(parsed, ParsedTransaction)
    cat = _match_category(categories, parsed.type, parsed.category_name)
    try:
        tx_date = date.fromisoformat(parsed.transaction_date).isoformat()
    except ValueError:
        tx_date = today_iso

    return {
        "type": parsed.type,
        "title": parsed.title.strip()[:120] or f"{cat['name']} entry",
        "amount": round(float(parsed.amount), 2),
        "category_id": cat["id"],
        "category_name": cat["name"],
        "transaction_date": tx_date,
        "payment_method": parsed.payment_method,
        "notes": parsed.notes.strip()[:300],
    }


def generate_spending_insights(
    config: dict[str, Any],
    *,
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    _require_key(config)
    system_instruction = (
        "You are a practical, insightful personal finance coach for an Indian college student. "
        "Analyze the JSON financial snapshot and return structured JSON insights. "
        "Cite exact numbers from the snapshot; do not invent transactions or balances. "
        "Go beyond repeating totals — highlight spending ratios, risks, and realistic student actions. "
        f"Format currency as {snapshot['currency']} (use ₹ for INR)."
    )
    prompt = f"Monthly financial snapshot (anonymized):\n{json.dumps(snapshot, indent=2)}"

    try:
        res = _call_gemini_structured(
            config,
            system_instruction=system_instruction,
            user_prompt=prompt,
            schema_cls=SpendingInsights,
        )
    except AiServiceError:
        raise
    except Exception as exc:
        logger.warning("Gemini insights error: %s", exc)
        raise AiServiceError(f"Gemini AI could not generate insights: {exc}") from exc

    assert isinstance(res, SpendingInsights)
    return res.model_dump()


def answer_budget_question(
    config: dict[str, Any],
    *,
    question: str,
    history: list[dict[str, str]],
    snapshot: dict[str, Any],
) -> str:
    _require_key(config)
    system_instruction = (
        "You are LedgerFlow AI, a helpful personal finance assistant for an Indian college student. "
        "Answer naturally and directly using ONLY the provided financial snapshot (never invent numbers). "
        f"Format currency as {snapshot['currency']} (use ₹ for INR). Keep replies crisp and actionable (under 150 words)."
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
        return _call_gemini_text(
            config,
            system_instruction=system_instruction,
            user_prompt=prompt,
        )
    except AiServiceError:
        raise
    except Exception as exc:
        logger.warning("Gemini chat error: %s", exc)
        raise AiServiceError(f"Gemini AI could not answer right now: {exc}") from exc
