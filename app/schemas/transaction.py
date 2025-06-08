# Pydantic schemas for Transaction
from pydantic import BaseModel, condecimal
from typing import Optional
from datetime import datetime

class TransactionCreate(BaseModel):
    amount: condecimal(gt=0, max_digits=10, decimal_places=2)
    description: Optional[str]
    date: Optional[datetime]
    category_id: int
    user_id: Optional[int]

class TransactionOut(BaseModel):
    id: int
    amount: condecimal(gt=0, max_digits=10, decimal_places=2)
    description: Optional[str]
    date: datetime
    category_id: int
    user_id: Optional[int]
    created_at: datetime

    class Config:
        orm_mode = True
