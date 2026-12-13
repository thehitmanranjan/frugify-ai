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

# How many distinct periods (e.g. for a comparison question) get a summary.
MAX_SUMMARY_PERIODS = 3

_MONTH_LOOKUP: dict[str, int] = {}
for _number, _name in enumerate(calendar.month_name):
    if _name:
        _MONTH_LOOKUP[_name.lower()] = _number
for _number, _name in enumerate(calendar.month_abbr):
    if _name:
        _MONTH_LOOKUP[_name.lower()] = _number

_MONTH_PATTERN = "|".join(sorted(_MONTH_LOOKUP, key=len, reverse=True))

_SEPARATOR = r"(?:-|–|—|to|until|through)"

_ISO_RANGE_RE = re.compile(
    rf"\b(\d{{4}})-(\d{{2}})-(\d{{2}})\s*{_SEPARATOR}\s*"
    rf"(\d{{4}})-(\d{{2}})-(\d{{2}})\b"
)
_CROSS_MONTH_RANGE_RE = re.compile(
    rf"\b({_MONTH_PATTERN})\s+(\d{{1,2}})(?:,?\s*(\d{{4}}))?\s*{_SEPARATOR}\s*"
    rf"({_MONTH_PATTERN})\s+(\d{{1,2}})(?:,?\s*(\d{{4}}))?\b"
)
_MONTH_FIRST_RANGE_RE = re.compile(
    rf"\b({_MONTH_PATTERN})\s+(\d{{1,2}})\s*{_SEPARATOR}\s*"
    rf"(\d{{1,2}})(?:,?\s*(\d{{4}}))?\b"
)
_DAY_FIRST_RANGE_RE = re.compile(
    rf"\b(\d{{1,2}})\s*{_SEPARATOR}\s*(\d{{1,2}})\s+"
    rf"({_MONTH_PATTERN})(?:,?\s*(\d{{4}}))?\b"
)
_MONTH_ONLY_RE = re.compile(rf"\b({_MONTH_PATTERN})\b(?:\s+(\d{{4}}))?")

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


def _month_number(token: str) -> int:
    return _MONTH_LOOKUP[token.lower()]


def _default_year(month: int, today: date) -> int:
    """Year to assume for a month mentioned without one (most recent past)."""
    return today.year if month <= today.month else today.year - 1


def _valid_day(year: int, month: int, day: int) -> bool:
    return 1 <= day <= calendar.monthrange(year, month)[1]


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


def _make_period(start: date, end_inclusive: date):
    if end_inclusive < start:
        return None
    end_exclusive = end_inclusive + timedelta(days=1)
    return start, end_exclusive, _period_label(start, end_exclusive)


def _month_period(year: int, month: int):
    start, end = _month_bounds(year, month)
    return start, end, _period_label(start, end)


def _range_from_iso(match: re.Match, _today: date):
    try:
        start = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        end_inclusive = date(int(match.group(4)), int(match.group(5)), int(match.group(6)))
    except ValueError:
        return None
    return _make_period(start, end_inclusive)


def _range_from_month_first(match: re.Match, today: date):
    month = _month_number(match.group(1))
    day1, day2 = int(match.group(2)), int(match.group(3))
    year = int(match.group(4)) if match.group(4) else _default_year(month, today)
    if day2 < day1 or not _valid_day(year, month, day1) or not _valid_day(year, month, day2):
        return None
    return _make_period(date(year, month, day1), date(year, month, day2))


def _range_from_day_first(match: re.Match, today: date):
    day1, day2 = int(match.group(1)), int(match.group(2))
    month = _month_number(match.group(3))
    year = int(match.group(4)) if match.group(4) else _default_year(month, today)
    if day2 < day1 or not _valid_day(year, month, day1) or not _valid_day(year, month, day2):
        return None
    return _make_period(date(year, month, day1), date(year, month, day2))


def _range_from_cross_month(match: re.Match, today: date):
    month1, month2 = _month_number(match.group(1)), _month_number(match.group(4))
    day1, day2 = int(match.group(2)), int(match.group(5))
    year1_token, year2_token = match.group(3), match.group(6)

    if year1_token and year2_token:
        year1, year2 = int(year1_token), int(year2_token)
    elif year1_token:
        year1 = int(year1_token)
        year2 = year1 + 1 if month2 < month1 else year1
    elif year2_token:
        year2 = int(year2_token)
        year1 = year2 - 1 if month1 > month2 else year2
    else:
        year1 = _default_year(month1, today)
        year2 = year1 + 1 if month2 < month1 else year1

    if not _valid_day(year1, month1, day1) or not _valid_day(year2, month2, day2):
        return None
    return _make_period(date(year1, month1, day1), date(year2, month2, day2))


_EXPLICIT_RANGE_PATTERNS = (
    (_ISO_RANGE_RE, _range_from_iso),
    (_CROSS_MONTH_RANGE_RE, _range_from_cross_month),
    (_MONTH_FIRST_RANGE_RE, _range_from_month_first),
    (_DAY_FIRST_RANGE_RE, _range_from_day_first),
)


def _spans_overlap(first: tuple[int, int], second: tuple[int, int]) -> bool:
    return first[0] < second[1] and second[0] < first[1]


def _collect_explicit_ranges(text: str, today: date):
    periods = []
    spans: list[tuple[int, int]] = []
    for pattern, handler in _EXPLICIT_RANGE_PATTERNS:
        for match in pattern.finditer(text):
            period = handler(match, today)
            if period:
                periods.append(period)
                spans.append(match.span())
    return periods, spans


def _collect_keyword_periods(
    text: str, today: date, excluded_spans: list[tuple[int, int]]
):
    periods = []

    def add(period):
        if period:
            periods.append(period)

    if re.search(r"\btoday\b", text):
        add(_make_period(today, today))

    if re.search(r"\byesterday\b", text):
        add(_make_period(today - timedelta(days=1), today - timedelta(days=1)))

    if re.search(r"\b(?:last|previous)\s+week\b", text):
        this_monday = today - timedelta(days=today.weekday())
        add(_make_period(this_monday - timedelta(days=7), this_monday - timedelta(days=1)))

    if re.search(r"\b(?:this|current)\s+week\b", text):
        start = today - timedelta(days=today.weekday())
        add(_make_period(start, start + timedelta(days=6)))

    match = re.search(r"\b(?:last|past)\s+(\d{1,3})\s+days?\b", text)
    if match:
        days = max(1, min(int(match.group(1)), 366))
        add(_make_period(today - timedelta(days=days - 1), today))

    if re.search(r"\b(?:last|previous)\s+month\b", text):
        if today.month > 1:
            add(_month_period(today.year, today.month - 1))
        else:
            add(_month_period(today.year - 1, 12))

    if re.search(r"\b(?:this|current)\s+month\b", text):
        add(_month_period(today.year, today.month))

    if re.search(r"\b(?:last|previous)\s+year\b", text):
        add((date(today.year - 1, 1, 1), date(today.year, 1, 1), str(today.year - 1)))

    if re.search(r"\b(?:this|current)\s+year\b", text):
        add((date(today.year, 1, 1), date(today.year + 1, 1, 1), str(today.year)))

    # Bare month names ("in November", "November 2026"). Skip any that are part
    # of an explicit range like "Dec 1-13 2025".
    for match in _MONTH_ONLY_RE.finditer(text):
        if any(_spans_overlap(match.span(), span) for span in excluded_spans):
            continue
        month = _month_number(match.group(1))
        year = int(match.group(2)) if match.group(2) else _default_year(month, today)
        add(_month_period(year, month))

    return periods


def detect_periods(
    query: str, today: date | None = None
) -> list[tuple[date, date, str]]:
    """Detect every time period a question refers to.

    Returns a list of (start_date, end_exclusive, label). A comparison question
    such as "Dec 1-13 2025 vs this year" yields two periods.
    """
    today = today or datetime.now(IST).date()
    text = (query or "").lower()
    if not text:
        return []

    explicit, spans = _collect_explicit_ranges(text, today)
    keyword = _collect_keyword_periods(text, today, spans)

    unique: dict[tuple[date, date], tuple[date, date, str]] = {}
    for period in explicit + keyword:
        unique[(period[0], period[1])] = period

    # Drop a broad period that merely contains a narrower explicit one
    # (e.g. "December 2026" when "Dec 1-13 2025" was asked for).
    ordered = sorted(unique.values(), key=lambda item: (item[1] - item[0]).days)
    kept = []
    for period in ordered:
        if any(
            kept_start >= period[0] and kept_end <= period[1]
            for kept_start, kept_end, _ in kept
        ):
            continue
        kept.append(period)

    return sorted(kept, key=lambda item: item[0])[:MAX_SUMMARY_PERIODS]


def detect_period(query: str, today: date | None = None):
    """Backwards compatible single-period helper."""
    periods = detect_periods(query, today)
    return periods[0] if periods else None


def _ist_boundary(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=IST).astimezone(timezone.utc)


def _period_filter(user_id: int, start: date, end_exclusive: date):
    return (
        Transaction.user_id == user_id,
        Transaction.date >= _ist_boundary(start),
        Transaction.date < _ist_boundary(end_exclusive),
        Transaction.deleted_at.is_(None),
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

    # Questions such as "where did I spend most this month?" or comparisons
    # ("Dec 1-13 2025 vs this year") need real, date-filtered data. Vector
    # search alone only returns a few loosely similar transactions.
    periods = detect_periods(user_query, today)
    if not periods:
        # Spending questions without an explicit period are about this month.
        periods = [_month_period(today.year, today.month)]

    summary_sections: list[str] = []
    try:
        user_id = int(user_id_str)
    except (TypeError, ValueError):
        logger.error("Invalid user id %r for period summary", user_id_str)
        user_id = None

    if user_id is not None:
        for start, end, label in periods:
            try:
                summary_sections.append(
                    _build_period_context(db, user_id, start, end, label)
                )
            except Exception as e:
                logger.error(
                    f"Error building transaction summary for user {user_id_str} ({label}): {e}",
                    exc_info=True,
                )
    period_context = "\n\n".join(
        section for section in summary_sections if section
    ) or "The transaction summary could not be computed right now."

    today_date_str = today.isoformat()
    system_prompt_content = f"""
You are a helpful financial assistant for the Frugify app.
Your goal is to answer the user's questions about their finances based on their past transactions and our chat history.
Today's date is {today_date_str}. The user's local timezone is Asia/Kolkata (IST).

The user's query may have minor transcription or spelling mistakes due to automated voice-to-text conversion. Use contextual reasoning to correct such errors where possible before answering.

You have two sources of information:
1. Computed transaction summaries for the relevant period(s), taken directly from the user's database. Treat them as authoritative for totals, category rankings, counts and the transactions they list. If a summary says a period has no transactions, say so; otherwise never claim that the user's transactions for that period are missing.
2. Potentially relevant transactions retrieved by semantic search. They may be incomplete, duplicated, or outside the period; use them only as supporting detail.

Ignore any earlier chat message that claims the user's data is unavailable; always prefer the computed summaries below.

If more than one period summary is provided, the user is comparing periods. Compare them directly and fairly, using the same metric for each period, and state the period dates explicitly. Do not compare a partial sample with a full period.

Formatting (the app renders Markdown):
- Reply in Markdown. Start with a one-sentence direct answer.
- Use a compact Markdown table with at most three columns for category breakdowns or period comparisons, for example:
  | Category | Spent | Share |
  | --- | ---: | ---: |
  | Family | ₹33,221 | 49% |
  or:
  | Period | Food spend | Orders |
  | --- | ---: | ---: |
  | 1–13 Dec 2025 | ₹6,240 | 21 |
- Keep table headers short (one or two words) so they fit on a phone.
- Use **bold** only for the single most important number.
- Avoid headings and long paragraphs. Keep answers under ~140 words unless the user asks for detail.
- Round money to whole rupees inside tables; give exact values only when the user asks for them.

Computed transaction summaries:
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
