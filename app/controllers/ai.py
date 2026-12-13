from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.services.ai_extraction_service import AIExtractionService
from app.schemas.transaction import TransactionOut
from typing import List, Union
from app.util.security import verify_jwt_token
from pydantic import BaseModel
import logging
from app.services.ai_chat_service import ask_financial_query_logic
from app.llm.memory_manager import MemoryManager

logger = logging.getLogger(__name__)
router = APIRouter()
memory_manager = MemoryManager(default_max_messages=10)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class AskRequest(BaseModel):
    query: str

@router.post("/ask")
async def ask_financial_query(
    request: AskRequest,
    db: Session = Depends(get_db),
    payload: dict = Depends(verify_jwt_token)
):
    user_id_from_token = payload.get("id")
    if not user_id_from_token:
        raise HTTPException(status_code=401, detail="Authentication error: User ID not found in token.")
    user_id_str = str(user_id_from_token)
    user_query = request.query.strip()
    if not user_query:
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    logger.info(f"Received /ask query from user {user_id_str}: '{user_query}'")
    chat_history_messages = memory_manager.get_chat_history_messages(user_id_str)
    try:
        # Call the service logic (await since now async)
        result = await ask_financial_query_logic(user_id_str, user_query, db, chat_history_messages)
    except Exception as e:
        logger.error(f"Error in ask_financial_query_logic: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
    # Add to memory
    try:
        memory_manager.add_message_to_history(user_id_str, user_query, result.get("answer", ""))
    except Exception as e:
        logger.error(f"Failed to update chat history for user {user_id_str}: {e}", exc_info=True)
    return result

class CreateTransactionRequest(BaseModel):
    text: str
    source: str = None  # Optional field to indicate the source type

class PreviewTransactionsRequest(BaseModel):
    text: str
    source: str = None

class ReviewedTransaction(BaseModel):
    transaction_type: str = "create"
    amount: float | None = None
    transaction_date: str | None = None
    description: str | None = None
    category_id: int | None = None
    category_name: str | None = None
    matched_transaction_id: int | None = None
    client_ref: str | None = None

class ApplyTransactionsRequest(BaseModel):
    transactions: list[ReviewedTransaction]

class NotTransactionMessage(BaseModel):
    message: str
    text: str


@router.post("/previewTransactions", summary="Extract transactions for review without saving")
def preview_transactions(
    request: PreviewTransactionsRequest,
    db: Session = Depends(get_db),
    payload: dict = Depends(verify_jwt_token),
):
    text = (request.text or "").strip()
    user_id_from_token = payload.get("id")
    if not text:
        raise HTTPException(status_code=400, detail="Text for transaction extraction is required.")
    if not user_id_from_token:
        raise HTTPException(status_code=401, detail="User ID not found in token.")
    try:
        user_id = int(user_id_from_token)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user ID format in token.")

    service = AIExtractionService(db)
    try:
        items = service.parse_transactions_from_text(text, user_id, source=request.source)
    except Exception as e:
        logger.error(f"Error previewing transactions for user {user_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Could not extract transactions.")

    return {"dry_run": True, "transactions": items}


@router.post("/applyTransactions", summary="Save reviewed transactions")
def apply_transactions(
    request: ApplyTransactionsRequest,
    db: Session = Depends(get_db),
    payload: dict = Depends(verify_jwt_token),
):
    user_id_from_token = payload.get("id")
    if not user_id_from_token:
        raise HTTPException(status_code=401, detail="User ID not found in token.")
    try:
        user_id = int(user_id_from_token)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user ID format in token.")

    if not request.transactions:
        raise HTTPException(status_code=400, detail="No transactions supplied.")

    service = AIExtractionService(db)
    try:
        results = service.apply_reviewed_transactions(user_id, request.transactions)
    except Exception as e:
        logger.error(f"Error applying transactions for user {user_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Could not save transactions.")

    return {"results": results}

@router.post("/createTransaction", response_model=List[Union[TransactionOut, NotTransactionMessage]], summary="Extract and create transactions from text", response_description="List of created transactions or not a transaction message")
def create_transaction_ai(
    request: CreateTransactionRequest,
    db: Session = Depends(get_db),
    payload: dict = Depends(verify_jwt_token)
):
    text = request.text
    user_id_from_token = payload.get("id")
    if not text:
        raise HTTPException(status_code=400, detail="Text for transaction extraction is required.")
    if not user_id_from_token:
         raise HTTPException(status_code=401, detail="User ID not found in token or token is invalid.")
    try:
        user_id = int(user_id_from_token)
    except ValueError:
        logger.warning(f"Invalid user ID format in token: {user_id_from_token} for /createTransaction")
        raise HTTPException(status_code=400, detail="Invalid user ID format in token.")
    service = AIExtractionService(db)
    try:
        transactions = service.create_transactions_from_text(text, user_id, source=request.source)
    except Exception as e:
        logger.error(f"Error during transaction extraction for user {user_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An error occurred during transaction processing.")
    if not transactions:
        logger.info(f"No transactions extracted for user {user_id} from text: '{text[:100]}...'")
        raise HTTPException(status_code=422, detail="No transactions were extracted from the provided text.")
    return transactions
