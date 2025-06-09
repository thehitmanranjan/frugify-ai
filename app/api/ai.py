from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.services.ai_extraction_service import AIExtractionService
from app.schemas.transaction import TransactionOut
from typing import List
from app.util.security import verify_jwt_token

router = APIRouter()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.post("/createTransaction", response_model=List[TransactionOut])
def create_transaction_ai(request: dict, db: Session = Depends(get_db), payload = Depends(verify_jwt_token)):
    text = request.get("text")
    user_id = payload["id"]

    if not text or not user_id:
        raise HTTPException(status_code=400, detail="text and userId are required")
    service = AIExtractionService(db)
    transactions = service.create_transactions_from_text(text, user_id)
    if not transactions:
        raise HTTPException(status_code=422, detail="No transactions extracted or created")
    return transactions
