# Service for AI chat logic (moved from controller)
from sqlalchemy.orm import Session
from app.services.vector_store_service import VectorStoreService, transaction_to_string
from app.llm.memory_manager import MemoryManager
from langchain_openai import ChatOpenAI
from langchain.schema import SystemMessage, HumanMessage
import datetime
import re
from app.models.transaction import Transaction
from sqlalchemy import extract, func
import logging
import os
from dotenv import load_dotenv

load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
logger = logging.getLogger(__name__)

memory_manager = MemoryManager(default_max_messages=10)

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

async def ask_financial_query_logic(user_id_str: str, user_query: str, db: Session, chat_history_messages: list):
    today = datetime.date.today()
    this_month_total = None
    this_month_context = ""
    this_year_total = None
    this_year_context = ""
    all_timeframe_transactions = []
    # Detect time-based queries
    if re.search(r"(spend|spent|expenditure|expenses?).*(this|current) month", user_query, re.IGNORECASE):
        try:
            month = today.month
            year = today.year
            transactions = db.query(Transaction).filter(
                Transaction.user_id == int(user_id_str),
                extract('month', Transaction.date) == month,
                extract('year', Transaction.date) == year
            ).order_by(Transaction.date.desc()).limit(100).all()
            all_timeframe_transactions = transactions
            total = sum(float(t.amount) for t in transactions)
            this_month_total = total
            this_month_context = f"The user has spent a total of ₹{this_month_total:.2f} in {today.strftime('%B %Y')}."
            logger.info(f"Computed this month's total: ₹{this_month_total:.2f} for user {user_id_str}")
        except Exception as e:
            logger.error(f"Error calculating this month's spending for user {user_id_str}: {e}", exc_info=True)
            this_month_context = "There was an error calculating this month's total spending."
    elif re.search(r"(spend|spent|expenditure|expenses?).*(this|current) year", user_query, re.IGNORECASE):
        try:
            year = today.year
            transactions = db.query(Transaction).filter(
                Transaction.user_id == int(user_id_str),
                extract('year', Transaction.date) == year
            ).order_by(Transaction.date.desc()).limit(100).all()
            all_timeframe_transactions = transactions
            total = sum(float(t.amount) for t in transactions)
            this_year_total = total
            this_year_context = f"The user has spent a total of ₹{this_year_total:.2f} in {today.year}."
            logger.info(f"Computed this year's total: ₹{this_year_total:.2f} for user {user_id_str}")
        except Exception as e:
            logger.error(f"Error calculating this year's spending for user {user_id_str}: {e}", exc_info=True)
            this_year_context = "There was an error calculating this year's total spending."

    # Vector store for other queries
    vector_store = VectorStoreService(db_session=db)
    try:
        retrieved_docs = vector_store.query_store(query=user_query, user_id=user_id_str, n_results=5)
        logger.info(f"Retrieved {len(retrieved_docs)} docs for user {user_id_str} from vector store.")
    except Exception as e:
        logger.error(f"Error querying vector store for user {user_id_str}: {e}", exc_info=True)
        retrieved_docs = []

    retrieved_context = "\n".join(retrieved_docs) if retrieved_docs else "No specific transactions found related to your current query."
    # Add time frame context
    context_parts = []
    if this_month_context:
        context_parts.append(this_month_context)
    if this_year_context:
        context_parts.append(this_year_context)
    if context_parts:
        retrieved_context = "\n".join(context_parts) + "\n" + retrieved_context
    # Add all transactions in time frame
    if all_timeframe_transactions:
        tx_strings = [transaction_to_string(t, db) for t in all_timeframe_transactions]
        retrieved_context = "\n".join(tx_strings) + "\n" + retrieved_context
    # Prompt
    today_date_str = today.isoformat()
    system_prompt_content = f"""
You are a helpful financial assistant for the Frugify app.
Your goal is to answer the user's questions about their finances based on their past transactions and our chat history.
Today's date is {today_date_str}.

The user's query may have minor transcription or spelling mistakes due to automated voice-to-text conversion. Use contextual reasoning to correct such errors where possible before answering.

Be concise and directly answer the question. If you don't know the answer or cannot find relevant information from the provided context or history, clearly state that.
Do not make up information.

Context from potentially relevant transactions (if any):
{retrieved_context}
"""
    messages_for_llm = [SystemMessage(content=system_prompt_content)]
    messages_for_llm.extend(chat_history_messages)
    messages_for_llm.append(HumanMessage(content=user_query))
    if not chat_model:
        raise Exception("AI service is currently unavailable. Please try again later.")
    ai_response_obj = await chat_model.ainvoke(messages_for_llm)
    ai_answer = ai_response_obj.content if hasattr(ai_response_obj, 'content') else str(ai_response_obj)
    response = {"answer": ai_answer}
    if this_month_total is not None:
        response["this_month_total"] = this_month_total
    if this_year_total is not None:
        response["this_year_total"] = this_year_total
    return response
