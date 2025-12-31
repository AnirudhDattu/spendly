from google import genai
from pydantic import BaseModel, Field
from google.genai.errors import ServerError
from app.config import settings
import asyncio

class Expense(BaseModel):
    amount: int = Field(gt=0)
    category: str
    description: str



client = genai.Client(api_key=settings.GEMINI_API_KEY)

def _sync_parse(text: str) -> dict:
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash-lite",
            contents=text,
            config={
                "response_mime_type": "application/json",
                "response_json_schema": Expense.model_json_schema(),
            },
        )
        return {"raw": response.text}
    except ServerError:
        return {"error": "AI_OVERLOADED"}
    except Exception as e:
        return {"error": "AI_FAILURE", "details": str(e)}

async def parse_expense(text: str) -> dict:
    return await asyncio.to_thread(_sync_parse, text)
