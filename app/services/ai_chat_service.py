# Service for AI chat logic (moved from controller)
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
import calendar
import logging
import re

from langchain.schema import SystemMessage, HumanMessage
from langchain_openai import ChatOpenAI
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.llm.ai_client import (
    OPENCODE_API_KEY,
    OPENCODE_BASE_URL,
    AI_CHAT_MODEL,
    get_ai_headers,
)
from app.llm.memory_manager import MemoryManager
from app.models.category import Category
from app.models.transaction import Transaction
from app.services.vector_store_service import VectorStoreService

logger = logging.getLogger(__name__)

memory_manager = MemoryManager(default_max_messages=10)

# The app is used from India; month boundaries should follow IST, not UTC.
IST = timezone(timedelta(hours=5, minutes=30))

# Cap how many individual transactions are put in the prompt. The summary
# totals are computed over the full period regardless of this cap.
MAX_SUMMARY_TRANSACTIONS = 120

_MONTH_LOOKUP = {
    name.lower(): number for number, name in enumerate(calendar.month_name) if name
}

_MONTH_PATTERN = "|".join(_MONTH_LOOKUP)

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


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    if month == 12:
        return start, date(year + 1, 1, 1)
    return start, date(year, month + 1, 1)


def _period_label(start: date, end_exclusive: date) -> str:
    """Human readable label, e.g. 'December 2026' for whole months."""
    if start.day == 1 and (end_exclusive - start).days >= 28:
        return f"{calendar.month_name[start.month]} {start.year}"

    last_day = end_exclusive - timedelta(days=1)
    if start == last_day:
        return start.strftime("%d %B %Y")
    return f"{start.strftime('%d %b %Y')} to {last_day.strftime('%d %b %Y')}"


def detect_period(query: str, today: date | None = None) -> tuple[date, date, str] | None:
    """Detect the time period a question refers to.

    Returns (start_date, end_date_exclusive, label) or None when the question
    has no explicit time reference.
    """
    today = today or datetime.now(IST).date()
    text = (query or "").lower()

    if re.search(r"\btoday\b", text):
        return today, today + timedelta(days=1), "Today"

    if re.search(r"\byesterday\b", text):
        start = today - timedelta(days=1)
        return start, start + timedelta(days=1), "Yesterday"

    if re.search(r"\b(?:last|previous)\s+week\b", text):
        this_monday = today - timedelta(days=today.weekday())
        start = this_monday - timedelta(days=7)
        return start, this_monday, _period_label(start, this_monday)

    if re.search(r"\b(?:this|current)\s+week\b", text):
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=7), "This week"

    match = re.search(r"\b(?:last|past)\s+(\d{1,3})\s+days?\b", text)
    if match:
        days = max(1, min(int(match.group(1)), 366))
        start = today - timedelta(days=days - 1)
        return start, today + timedelta(days=1), f"Last {days} days"

    if re.search(r"\b(?:last|previous)\s+month\b", text):
        if today.month > 1:
            year, month = today.year, today.month - 1
        else:
            year, month = today.year - 1, 12
        start, end = _month_bounds(year, month)
        return start, end, _period_label(start, end)

    if re.search(r"\b(?:this|current)\s+month\b", text):
        start, end = _month_bounds(today.year, today.month)
        return start, end, _period_label(start, end)

    if re.search(r"\b(?:last|previous)\s+year\b", text):
        start = date(today.year - 1, 1, 1)
        end = date(today.year, 1, 1)
        return start, end, str(today.year - 1)

    if re.search(r"\b(?:this|current)\s+year\b", text):
        start = date(today.year, 1, 1)
        end = date(today.year + 1, 1, 1)
        return start, end, str(today.year)

    match = re.search(rf"\b({_MONTH_PATTERN})\b(?:\s+(?:of\s+)?(\d{{4}}))?", text)
    if match:
        month = _MONTH_LOOKUP[match.group(1)]
        if match.group(2):
            year = int(match.group(2))
        else:
            # "in March" said in December means the most recent March.
            year = today.year if month <= today.month else today.year - 1
        start, end = _month_bounds(year, month)
        return start, end, _period_label(start, end)

    return None


def _ist_boundary(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=IST).astimezone(timezone.utc)


def _period_filter(user_id: int, start: date, end_exclusive: date):
    return (
        Transaction.user_id == user_id,
        Transaction.date >= _ist_boundary(start),
        Transaction.date < _ist_boundary(end_exclusive),
    )


def _category_lookup(db: Session) -> dict[int, Category]:
    return {category.id: category for category in db.query(Category).all()}


def _build_period_context(
    db: Session,
    user_id: int,
    start: date,
    end_exclusive: date,
    label: str,
) -> str:
    """Build an authoritative summary of one period from the database."""
    filters = _period_filter(user_id, start, end_exclusive)

    total_count = db.query(func.count(Transaction.id)).filter(*filters).scalar() or 0
    if not total_count:
        return (
            f"Transaction summary for {label} "
            f"({start.isoformat()} to {(end_exclusive - timedelta(days=1)).isoformat()}): "
            "the database contains no transactions for this user in this period."
        )

    transactions = (
        db.query(Transaction)
        .filter(*filters)
        .order_by(Transaction.date.desc())
        .limit(MAX_SUMMARY_TRANSACTIONS)
        .all()
    )
    categories = _category_lookup(db)

    total_spent = 0.0
    total_income = 0.0
    category_totals: dict[str, dict[str, float]] = defaultdict(
        lambda: {"total": 0.0, "count": 0}
    )
    lines: list[str] = []

    for transaction in transactions:
        category = categories.get(transaction.category_id)
        name = category.name if category else "Uncategorized"
        amount = float(transaction.amount or 0)
        if hasattr(transaction.date, "strftime"):
            when = transaction.date.strftime("%Y-%m-%d")
        else:
            when = str(transaction.date or "")[:10]
        suffix = f" ({transaction.description})" if transaction.description else ""
        is_income = bool(category and (category.type or "").lower() == "income")

        if is_income:
            total_income += amount
            lines.append(f"{when}: received \u20b9{amount:.2f} as {name}{suffix}")
        else:
            total_spent += amount
            entry = category_totals[name]
            entry["total"] += amount
            entry["count"] += 1
            lines.append(f"{when}: spent \u20b9{amount:.2f} on {name}{suffix}")

    ranked = sorted(
        category_totals.items(), key=lambda item: item[1]["total"], reverse=True
    )

    header = [
        f"Transaction summary for {label} "
        f"({start.isoformat()} to {(end_exclusive - timedelta(days=1)).isoformat()}), "
        "computed directly from the database:",
        f"- Transactions recorded: {total_count}",
        f"- Total spent: \u20b9{total_spent:.2f}",
    ]
    if total_income:
        header.append(f"- Total received: \u20b9{total_income:.2f}")
    if ranked:
        header.append("- Spending by category (highest first):")
        header.extend(
            f"  - {name}: \u20b9{data['total']:.2f} across {int(data['count'])} transaction(s)"
            for name, data in ranked[:8]
        )

    header.append("Transactions, newest first:")
    header.extend(lines)
    if total_count > len(transactions):
        header.append(
            f"... {total_count - len(transactions)} older transaction(s) in this period "
            "are not listed individually; the category totals above cover all of them."
        )
    return "\n".join(header)


async def ask_financial_query_logic(
    user_id_str: str, user_query: str, db: Session, chat_history_messages: list
):
    today = datetime.now(IST).date()

    # Vector store for other queries
    vector_store = VectorStoreService(db_session=db)
    try:
        retrieved_docs = vector_store.query_store(
            query=user_query, user_id=user_id_str, n_results=5
        )
        logger.info(
            f"Retrieved {len(retrieved_docs)} docs for user {user_id_str} from vector store."
        )
    except Exception as e:
        logger.error(
            f"Error querying vector store for user {user_id_str}: {e}", exc_info=True
        )
        retrieved_docs = []

    retrieved_context = (
        "\n".join(retrieved_docs)
        if retrieved_docs
        else "No specific transactions found related to your current query."
    )

    # Questions such as "where did I spend most this month?" need real,
    # date-filtered data. Vector search alone only returns a few loosely
    # similar transactions, so compute a summary for the relevant period.
    period = detect_period(user_query, today)
    if period is None:
        # Spending questions without an explicit period are about this month.
        start, end = _month_bounds(today.year, today.month)
        period = (start, end, _period_label(start, end))

    try:
        period_context = _build_period_context(db, int(user_id_str), *period)
    except (TypeError, ValueError):
        logger.error("Invalid user id %r for period summary", user_id_str)
        period_context = ""
    except Exception as e:
        logger.error(
            f"Error building transaction summary for user {user_id_str}: {e}",
            exc_info=True,
        )
        period_context = "The transaction summary could not be computed right now."

    today_date_str = today.isoformat()
    system_prompt_content = f"""
You are a helpful financial assistant for the Frugify app.
Your goal is to answer the user's questions about their finances based on their past transactions and our chat history.
Today's date is {today_date_str}. The user's local timezone is Asia/Kolkata (IST).

The user's query may have minor transcription or spelling mistakes due to automated voice-to-text conversion. Use contextual reasoning to correct such errors where possible before answering.

You have two sources of information:
1. A computed transaction summary for the relevant period, taken directly from the user's database. Treat it as authoritative for totals, category rankings, counts and the transactions it lists. If it says the period has no transactions, say so; otherwise never claim that the user's transactions for that period are missing.
2. Potentially relevant transactions retrieved by semantic search. They may be incomplete, duplicated, or outside the period; use them only as supporting detail.

Ignore any earlier chat message that claims the user's data is unavailable; always prefer the computed summary below.

Formatting (the app renders Markdown):
- Reply in Markdown. Start with a one-sentence direct answer.
- When listing 3 or more categories, amounts or items, use a compact Markdown table with at most three columns, for example:
  | Category | Spent | Share |
  | --- | ---: | ---: |
  | Family | ₹33,221 | 49% |
- Use **bold** only for the single most important number.
- Avoid headings and long paragraphs. Keep answers under ~140 words unless the user asks for detail.
- Round money to whole rupees inside tables; give exact values only when the user asks for them.

Computed transaction summary:
{period_context}

Context from potentially relevant transactions (if any):
{retrieved_context}
"""
    messages_for_llm = [SystemMessage(content=system_prompt_content)]
    messages_for_llm.extend(chat_history_messages)
    messages_for_llm.append(HumanMessage(content=user_query))
    if not chat_model:
        raise Exception("AI service is currently unavailable. Please try again later.")
    ai_response_obj = await chat_model.ainvoke(messages_for_llm)
    ai_answer = (
        ai_response_obj.content
        if hasattr(ai_response_obj, "content")
        else str(ai_response_obj)
    )
    response = {"answer": ai_answer}

    return response
