from pydantic import BaseModel, ValidationError, Field

class ExpenseModel(BaseModel):
    amount: int = Field(gt=0, description="Expense amount must be positive")
    category: str
    description: str
