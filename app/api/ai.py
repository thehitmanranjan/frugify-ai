from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.services.ai_extraction_service import AIExtractionService # Existing
from app.schemas.transaction import TransactionOut # Existing
from typing import List, Dict # Dict might not be directly used in type hints now
from app.util.security import verify_jwt_token # Existing

# New Imports
import datetime # For today's date
from app.services.vector_store_service import VectorStoreService
from app.llm.memory_manager import MemoryManager
from langchain_openai import ChatOpenAI
# Using langchain.schema for message types as it's broadly compatible.
from langchain.schema import SystemMessage, HumanMessage, AIMessage
from pydantic import BaseModel
import os
from dotenv import load_dotenv
import logging

load_dotenv() # Ensure environment variables are loaded
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Configure basic logging (if not already configured elsewhere in app)
# This basicConfig should ideally be at the application entry point (e.g., main.py)
# and not in a module that might be imported multiple times.
# For now, assuming it's safe or will be moved.
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = APIRouter()

# Initialize services that maintain state or are expensive to create
memory_manager = MemoryManager(default_max_messages=10) # Manages chat histories

# Initialize ChatOpenAI model
if not OPENAI_API_KEY:
    logger.error("OPENAI_API_KEY not found at startup. The /ask endpoint functionality will be impaired.")
    chat_model = None
else:
    try:
        chat_model = ChatOpenAI(api_key=OPENAI_API_KEY, model_name="gpt-4.1-nano")
        logger.info("ChatOpenAI model initialized successfully.")
    except Exception as e:
        logger.error(f"Failed to initialize ChatOpenAI: {e}", exc_info=True)
        chat_model = None

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Pydantic model for the /ask request
class AskRequest(BaseModel):
    query: str

# New /ask endpoint
@router.post("/ask")
async def ask_financial_query(
    request: AskRequest,
    db: Session = Depends(get_db),
    payload: dict = Depends(verify_jwt_token)
):
    if not chat_model:
        logger.critical("Chat model is not available. /ask endpoint cannot function.")
        raise HTTPException(status_code=503, detail="AI service is currently unavailable. Please try again later.")

    user_id_from_token = payload.get("id")
    if not user_id_from_token:
        raise HTTPException(status_code=401, detail="Authentication error: User ID not found in token.")

    user_id_str = str(user_id_from_token)
    user_query = request.query.strip()

    if not user_query:
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    logger.info(f"Received /ask query from user {user_id_str}: '{user_query}'")

    # 1. Initialize VectorStoreService (needs db session per request)
    vector_store = VectorStoreService(db_session=db)

    # 2. Retrieve relevant transactions
    try:
        retrieved_docs = vector_store.query_store(query=user_query, user_id=user_id_str, n_results=5)
        logger.info(f"Retrieved {len(retrieved_docs)} docs for user {user_id_str} from vector store.")
    except Exception as e:
        logger.error(f"Error querying vector store for user {user_id_str}: {e}", exc_info=True)
        # Avoid exposing internal error details to client, but signal that data retrieval failed.
        raise HTTPException(status_code=500, detail="There was an issue retrieving your financial data.")

    retrieved_context = "\n".join(retrieved_docs) if retrieved_docs else "No specific transactions found related to your current query."

    # 3. Get chat history
    chat_history_messages = memory_manager.get_chat_history_messages(user_id_str)
    logger.info(f"Retrieved {len(chat_history_messages)} messages from chat history for user {user_id_str}.")

    # 4. Construct the prompt for OpenAI
    today_date_str = datetime.date.today().isoformat()
    system_prompt_content = f"""
You are a helpful financial assistant for the Frugify app.
Your goal is to answer the user's questions about their finances based on their past transactions and our chat history.
Today's date is {today_date_str}.
Be concise and directly answer the question. If you don't know the answer or cannot find relevant information from the provided context or history, clearly state that.
Do not make up information.

Context from potentially relevant transactions (if any):
{retrieved_context}
"""

    messages_for_llm = [SystemMessage(content=system_prompt_content)]
    messages_for_llm.extend(chat_history_messages)
    messages_for_llm.append(HumanMessage(content=user_query))

    # 5. Get response from OpenAI
    try:
        ai_response_obj = await chat_model.ainvoke(messages_for_llm)
        ai_answer = ai_response_obj.content
        logger.info(f"Successfully received AI answer for user {user_id_str}.")
    except Exception as e:
        logger.error(f"Error calling OpenAI LLM for user {user_id_str}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="The AI service encountered an error processing your query.")

    # 6. Add current query and AI response to memory
    try:
        memory_manager.add_message_to_history(user_id_str, user_query, ai_answer)
        logger.info(f"Updated chat history for user {user_id_str}.")
    except Exception as e:
        logger.error(f"Failed to update chat history for user {user_id_str}: {e}", exc_info=True)
        # Continue without failing the request, as the user has received an answer.

    # 7. Return the answer
    return {"answer": ai_answer}

class CreateTransactionRequest(BaseModel):
    text: str

# Existing endpoint - ensure it's not disturbed
@router.post("/createTransaction", response_model=List[TransactionOut], summary="Extract and create transactions from text", response_description="List of created transactions")
def create_transaction_ai(
    request: CreateTransactionRequest,  # Use Pydantic model for request body
    db: Session = Depends(get_db),
    payload: dict = Depends(verify_jwt_token)
):
    text = request.text
    user_id_from_token = payload.get("id")

    if not text:
        raise HTTPException(status_code=400, detail="Text for transaction extraction is required.")
    if not user_id_from_token: # verify_jwt_token should handle unauthorized access
         raise HTTPException(status_code=401, detail="User ID not found in token or token is invalid.")

    try:
        user_id = int(user_id_from_token)
    except ValueError:
        logger.warning(f"Invalid user ID format in token: {user_id_from_token} for /createTransaction")
        raise HTTPException(status_code=400, detail="Invalid user ID format in token.")

    service = AIExtractionService(db)
    try:
        transactions = service.create_transactions_from_text(text, user_id)
    except Exception as e:
        logger.error(f"Error during transaction extraction for user {user_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An error occurred during transaction processing.")

    if not transactions: # This means service returned empty list or None
        # Returning an empty list with 200 OK if no transactions were found might be better than 422.
        # For now, maintaining the 422 for "no transactions extracted".
        logger.info(f"No transactions extracted for user {user_id} from text: '{text[:100]}...'")
        raise HTTPException(status_code=422, detail="No transactions were extracted from the provided text.")
    return transactions
