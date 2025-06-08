from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_db
from schemas import TransactionRequest, TransactionsResponse
from services import get_categories
from ai_extraction_service import extract_transactions

router = APIRouter()

@router.post("/extract", response_model=TransactionsResponse)
async def extract_transactions_endpoint(
    request: TransactionRequest,
    db: AsyncSession = Depends(get_db)
):
    categories = await get_categories(db)
    if not categories:
        raise HTTPException(status_code=400, detail="No categories found in database.")
    result = extract_transactions(request.text, categories)
    if not result:
        raise HTTPException(status_code=500, detail="Failed to extract transactions.")
    return {"transactions": result}
