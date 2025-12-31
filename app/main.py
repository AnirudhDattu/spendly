from fastapi import FastAPI
from app.routes.telegram import router as telegram_router

app = FastAPI(title="Telegram AI Expense Tracker")

@app.get("/health")
async def health_check():
    return {"status": "ok"}

app.include_router(telegram_router)
