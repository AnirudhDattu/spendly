from fastapi import APIRouter, Request, HTTPException
from typing import Dict
import json
import httpx
import uuid
import time

from pydantic import ValidationError

from app.services.gemini import parse_expense
from app.models.expense import ExpenseModel
from app.config import settings

router = APIRouter()

# =========================
# Session Store
# =========================
ACTIVE_SESSIONS: Dict[int, dict] = {}
SESSION_TIMEOUT = 10 * 60  # 10 minutes


# =========================
# Helpers
# =========================
async def send_message(chat_id: int, text: str, reply_markup: dict | None = None):
    async with httpx.AsyncClient() as client:
        payload = {"chat_id": chat_id, "text": text}
        if reply_markup:
            payload["reply_markup"] = reply_markup

        await client.post(
            f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
            json=payload
        )


# =========================
# Webhook
# =========================
@router.post("/webhook/telegram")
async def telegram_webhook(request: Request):
    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    if secret != settings.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Invalid Telegram secret")

    update = await request.json()

    # =========================
    # Handle callbacks
    # =========================
    callback = update.get("callback_query")
    if callback:
        chat_id = callback["message"]["chat"]["id"]
        data = callback.get("data")

        # Acknowledge callback
        async with httpx.AsyncClient() as client:
            await client.post(
                f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/answerCallbackQuery",
                json={"callback_query_id": callback["id"]}
            )

        session = ACTIVE_SESSIONS.get(chat_id)
        if not session:
            await send_message(chat_id, "⚠️ This session has expired.")
            return {"ok": True}

        action, session_id = data.split(":")
        if session_id != session["session_id"]:
            return {"ok": True}

        if action == "CONFIRM":
            expenses = session["expenses"]
            ACTIVE_SESSIONS.pop(chat_id)

            summary = "\n".join(
                f"- {e.description} — {e.amount} ({e.category})"
                for e in expenses
            )

            await send_message(
                chat_id,
                "💾 Expenses confirmed:\n\n" + summary + "\n\nSaving comes next."
            )

        elif action == "CANCEL":
            ACTIVE_SESSIONS.pop(chat_id)
            await send_message(chat_id, "❌ All pending expenses cancelled.")

        return {"ok": True}

    # =========================
    # Handle messages
    # =========================
    message = update.get("message")
    if not message:
        return {"ok": True}

    text = message.get("text")
    chat = message.get("chat")
    if not text or not chat:
        return {"ok": True}

    chat_id = chat["id"]

    # =========================
    # /start
    # =========================
    if text.startswith("/start"):
        await send_message(
            chat_id,
            "👋 Welcome!\n\n"
            "Send expenses like:\n"
            "Coffee 120\n"
            "Lunch 250\n"
            "Uber 180\n\n"
            "You can send multiple lines or multiple messages."
        )
        return {"ok": True}

    # =========================
    # Prepare session (do NOT mutate yet)
    # =========================
    now = time.time()
    session = ACTIVE_SESSIONS.get(chat_id)

    if not session or (now - session["last_update"] > SESSION_TIMEOUT):
        session = {
            "session_id": uuid.uuid4().hex,
            "expenses": [],
            "created_at": now,
            "last_update": now,
        }
        ACTIVE_SESSIONS[chat_id] = session

    # =========================
    # Parse expenses (batch)
    # =========================
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    new_expenses: list[ExpenseModel] = []

    for line in lines:
        parsed = await parse_expense(line)
        if not isinstance(parsed, dict) or "raw" not in parsed:
            continue

        try:
            data = json.loads(parsed["raw"])
            if not isinstance(data, dict):
                continue

            expense = ExpenseModel(**data)

            if expense.amount <= 0:
                continue
            if expense.description.lower() in {"string", "text", "unknown"}:
                continue

            new_expenses.append(expense)

        except (json.JSONDecodeError, ValidationError, ValueError):
            continue

    # =========================
    # If nothing parsed → DO NOT touch session
    # =========================
    if not new_expenses:
        await send_message(
            chat_id,
            "❌ I couldn’t understand any expenses.\n\n"
            "Try:\n"
            "Coffee 120\n"
            "Lunch 250\n"
            "Uber 180"
        )
        return {"ok": True}

    # =========================
    # Commit parsed expenses
    # =========================
    session["expenses"].extend(new_expenses)
    session["last_update"] = now

    summary = "\n".join(
        f"{i+1}. {e.description} — {e.amount} ({e.category})"
        for i, e in enumerate(session["expenses"])
    )

    reply_text = (
        f"✅ {len(new_expenses)} expense(s) added ({len(session['expenses'])} pending).\n\n"
        "Pending expenses:\n"
        f"{summary}\n\n"
        "Confirm to save all, or cancel."
    )

    await send_message(
        chat_id,
        reply_text,
        reply_markup={
            "inline_keyboard": [
                [
                    {
                        "text": "✅ Confirm",
                        "callback_data": f"CONFIRM:{session['session_id']}",
                    },
                    {
                        "text": "❌ Cancel",
                        "callback_data": f"CANCEL:{session['session_id']}",
                    },
                ]
            ]
        },
    )

    return {"ok": True}
