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

# Stores one pending expense per chat
PENDING_EXPENSES: Dict[int, ExpenseModel] = {}


@router.post("/webhook/telegram")
async def telegram_webhook(request: Request):
    # Verify Telegram secret
    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    if secret != settings.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Invalid Telegram secret")

    update = await request.json()

    # =========================
    # Handle inline buttons
    # =========================
    callback = update.get("callback_query")
    if callback:
        chat_id = callback["message"]["chat"]["id"]
        data = callback.get("data")

        if data == "CONFIRM_EXPENSE" and chat_id in PENDING_EXPENSES:
            expense = PENDING_EXPENSES.pop(chat_id)
            reply_text = (
                "💾 Expense confirmed.\n\n"
                f"Amount: {expense.amount}\n"
                f"Category: {expense.category}\n"
                f"Description: {expense.description}\n\n"
                "Saving coming next."
            )

        elif data == "CANCEL_EXPENSE" and chat_id in PENDING_EXPENSES:
            PENDING_EXPENSES.pop(chat_id)
            reply_text = "❌ Expense cancelled."

        else:
            reply_text = "⚠️ No pending expense found."

        async with httpx.AsyncClient() as client:
            await client.post(
                f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": reply_text
                }
            )

        return {"ok": True}

    # =========================
    # Handle normal messages
    # =========================
    message = update.get("message")
    if not message:
        return {"ok": True}

    text = message.get("text")
    chat = message.get("chat")

    if not text or not chat:
        return {"ok": True}

    chat_id = chat.get("id")

    # =========================
    # /start command
    # =========================
    if text.startswith("/start"):
        async with httpx.AsyncClient() as client:
            await client.post(
                f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": (
                        "👋 Welcome! Send me an expense like:\n\n"
                        "Coffee 120\n"
                        "Lunch 350"
                    )
                }
            )
        return {"ok": True}

    # =========================
    # Parse expense using Gemini
    # =========================
    parsed = await parse_expense(text)

    # Guard: Gemini must return "raw"
    if not isinstance(parsed, dict) or "raw" not in parsed:
        reply_text = (
            "❌ I couldn’t understand this expense.\n\n"
            "Please send something like:\n"
            "• Lunch 250\n"
            "• Uber 180\n"
            "• Coffee 120"
        )
    else:
        try:
            expense_data = json.loads(parsed["raw"])

            # Guardrail: must be dict
            if not isinstance(expense_data, dict):
                raise ValueError("Invalid JSON structure")

            expense = ExpenseModel(**expense_data)
            PENDING_EXPENSES[chat_id] = expense

            reply_text = (
                "✅ Parsed successfully:\n\n"
                f"Amount: {expense.amount}\n"
                f"Category: {expense.category}\n"
                f"Description: {expense.description}\n\n"
                "Reply YES to save or NO to cancel."
            )

        except (json.JSONDecodeError, ValidationError, ValueError):
            reply_text = (
                "❌ I couldn’t understand this expense.\n\n"
                "Please send something like:\n"
                "• Lunch 250\n"
                "• Uber 180\n"
                "• Coffee 120\n\n"
                "Amount must be greater than 0."
            )


        except (json.JSONDecodeError, ValidationError, ValueError):
            reply_text = (
                "❌ I couldn’t understand this expense.\n\n"
                "Please send something like:\n"
                "• Lunch 250\n"
                "• Uber 180\n"
                "• Coffee 120\n\n"
                "Amount must be greater than 0."
            )

    # =========================
    # Send response with buttons
    # =========================
    async with httpx.AsyncClient() as client:
        await client.post(
            f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": reply_text,
                "reply_markup": {
                    "inline_keyboard": [
                        [
                            {
                                "text": "✅ Confirm",
                                "callback_data": "CONFIRM_EXPENSE"
                            },
                            {
                                "text": "❌ Cancel",
                                "callback_data": "CANCEL_EXPENSE"
                            }
                        ]
                    ]
                }
            }
        )

    return {"ok": True}
