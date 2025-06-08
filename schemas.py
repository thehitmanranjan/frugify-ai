from pydantic import BaseModel
from typing import List

class TransactionRequest(BaseModel):
    text: str

class TransactionResponse(BaseModel):
    transaction_date: str
    description: str
    category: str
    amount: int

class TransactionsResponse(BaseModel):
    transactions: List[TransactionResponse]
