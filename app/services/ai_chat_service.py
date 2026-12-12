# Service for AI chat logic (moved from controller)
from sqlalchemy.orm import Session
from app.services.vector_store_service import VectorStoreService, transaction_to_string
from app.llm.memory_manager import MemoryManager
from app.llm.ai_client import (
    OPENCODE_API_KEY,
    OPENCODE_BASE_URL,
    AI_CHAT_MODEL,
    get_ai_headers,
)
from langchain_openai import ChatOpenAI
from langchain.schema import SystemMessage, HumanMessage
import datetime
import logging

logger = logging.getLogger(__name__)

memory_manager = MemoryManager(default_max_messages=10)

try:
    chat_model = ChatOpenAI(
        api_key=OPENCODE_API_KEY,
        base_url=OPENCODE_BASE_URL,
        model_name=AI_CHAT_MODEL,
        temperature=0,
        default_headers=get_ai_headers(),
    )
    logger.info(f"OpenCode chat model initialized: {AI_CHAT_MODEL}")
except Exception as e:
    logger.error(f"Failed to initialize OpenCode chat model: {e}", exc_info=True)
    chat_model = None

async def ask_financial_query_logic(user_id_str: str, user_query: str, db: Session, chat_history_messages: list):
    today = datetime.date.today()

    # Vector store for other queries
    vector_store = VectorStoreService(db_session=db)
    try:
        retrieved_docs = vector_store.query_store(query=user_query, user_id=user_id_str, n_results=5)
        logger.info(f"Retrieved {len(retrieved_docs)} docs for user {user_id_str} from vector store.")
    except Exception as e:
        logger.error(f"Error querying vector store for user {user_id_str}: {e}", exc_info=True)
        retrieved_docs = []

    retrieved_context = "\n".join(retrieved_docs) if retrieved_docs else "No specific transactions found related to your current query."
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
   
    return response
