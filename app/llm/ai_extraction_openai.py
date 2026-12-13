import datetime
import json
import logging
import re

import pytz

from app.llm.ai_client import get_ai_client, AI_EXTRACTION_MODEL

logger = logging.getLogger(__name__)

client = get_ai_client()

MAX_EXTRACTED_TRANSACTIONS = 20

_SCHEMA_EXAMPLE = """[
  {
    "transaction_date": "2025-06-07",
    "description": "Zomato order",
    "category": "Food",
    "amount": 500,
    "transaction_type": "create"
  }
]"""


def _parse_json_payload(content):
    """Parse a JSON array (or {"transactions": [...]}) out of a model reply."""
    if not content:
        return None

    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", content, re.IGNORECASE)
    candidate = fenced.group(1) if fenced else content

    first_array = candidate.find("[")
    last_array = candidate.rfind("]")
    if first_array != -1 and last_array > first_array:
        candidate = candidate[first_array : last_array + 1]

    try:
        parsed = json.loads(candidate.strip())
    except Exception:
        return None

    if isinstance(parsed, dict):
        if isinstance(parsed.get("transactions"), list):
            return parsed["transactions"]
        return [parsed]
    if isinstance(parsed, list):
        return parsed
    return None


def _repair_json(raw_content):
    """Ask the model once more to turn malformed output into strict JSON."""
    repair_prompt = f"""You convert malformed output into a strict JSON array.

Required schema (one object per transaction):
{_SCHEMA_EXAMPLE}

Rules:
- Return ONLY the JSON array. No markdown fences, no explanation.
- Preserve every valid transaction present in the input.
- Keep only entries that have a numeric amount, except for "delete" entries.
- Do not invent transactions or amounts.

Malformed input:
{raw_content}
"""
    try:
        response = client.chat.completions.create(
            model=AI_EXTRACTION_MODEL,
            messages=[{"role": "user", "content": repair_prompt}],
            temperature=0,
        )
        return response.choices[0].message.content or ""
    except Exception as error:
        logger.error("JSON repair request failed: %s", error)
        return ""


def _parse_with_repair(content):
    parsed = _parse_json_payload(content)
    if parsed is not None:
        return parsed

    logger.warning("Extraction returned malformed JSON; attempting one repair pass")
    repaired = _repair_json(content)
    parsed = _parse_json_payload(repaired)
    if parsed is None:
        logger.error("JSON repair failed; raw output: %s", (content or "")[:500])
    return parsed


def extract_transactions(text, categories, source=None):
    ist = pytz.timezone("Asia/Kolkata")
    now = datetime.datetime.now(ist)
    today = now.strftime("%Y-%m-%d")
    weekday = now.strftime("%A")
    category_list = ", ".join(categories)

    if source == "message":
        prompt = f"""
You are an expert financial assistant.

Today's date is {today} ({weekday}).

The following input is a **short transactional message** captured from a notification. These messages often lack context and full sentence structure. You must:
- Carefully analyze and interpret the information
- Infer the most probable **transaction category** from the following list: [{category_list}]
- Do NOT create new categories or use 'Others'. Pick the closest relevant category only.
- Derive a concise, **human-readable description** for the transaction (e.g., "Jio Recharge", "Swiggy Food Order", "ATM Withdrawal").
- Extract the **amount** and the **transaction_date** (in YYYY-MM-DD format). If the date is missing or unclear, use today's date.
- Always assume the transaction_type is "create" unless there's a clear indication of an edit or cancellation.
- For any **credited** amount (e.g., salary, cashback, refund), infer an **income-related** category.
- If the message **does not clearly mention a credited or debited amount**, or it's not reasonably inferable as a financial transaction, **ignore it**.
- If the message includes phrases like "Not you? Call...", still treat it as a valid transaction **if an amount, direction (sent/credited/debited/txn etc..), and account reference are clearly present**.
- Do NOT include messages that mention OTPs, authentication codes, or similar security codes.

IMPORTANT:
- The `category` must be exactly one of [{category_list}] without any added labels like "(income)" or "(expense)" and no trailing spaces.
- Apply reasoning to determine whether the message is about a transaction. If **not**, return exactly:
[{{"is_transaction_message": false}}]

Otherwise return ONLY this JSON array (no fences, no commentary):
{_SCHEMA_EXAMPLE}

Input Notification:
{text}
"""
    else:
        prompt = f"""
You are an expert financial assistant that turns a spoken story into structured transactions.

Today is {today} ({weekday}), timezone Asia/Kolkata (IST).

The user dictated a story, up to about one minute long. It may be rambling, out of order, and contain speech-to-text errors (e.g. "blinket" for Blinkit, "R C H R C" for RCHRC). Your job is to extract EVERY real money movement as its own transaction, in the order it happened.

Rules:
- One entry per distinct purchase, payment, receipt or transfer. Do not merge separate purchases; do not split one purchase into several.
- Amount is a plain number in Indian Rupees. Strip symbols and commas. Never guess an amount that was not said; skip that transaction instead.
- If the amount is a range or approximate ("around 500"), use the stated number.
- Resolve relative dates against today ({today}, {weekday}):
  "today" = {today}, "yesterday" = the day before, "last Friday" = the most recent Friday before today, "day before yesterday" = two days ago, "this morning/evening" = today. If no date is mentioned, use {today}.
  If the user names today's weekday ({weekday}) without saying "last", treat it as today.
- Keep dates in YYYY-MM-DD and chronological.
- Description: a short merchant/item label, in normal spelling ("Blinkit groceries", "Lunch at RCHRC", "Electricity bill"). Correct obvious speech-to-text errors.
- Direction: money paid/spent/debited/bought → pick an expense category. Money received/credited/refund/salary/cashback → pick an income category.
- Ignore chatter that is not a money movement: plans, budgets, balances, reminders, OTPs, "I should save more", questions.
- Corrections: if the user changes an amount within this same story ("actually it was 300, not 250"), output the final corrected transaction exactly once as a "create". Use "edit" only when the user refers to a transaction from an earlier session/message.
- Cancellations: "cancel that", "remove the last one", "delete it" → a "delete" entry. A delete entry may omit amount and category.
- If the story contains no real money movement, return exactly: []

Category must be exactly one of: [{category_list}]
Never invent categories and never use "Others". Pick the closest category from the list.

Return at most {MAX_EXTRACTED_TRANSACTIONS} entries.

Return ONLY a JSON array in this shape (no markdown fences, no commentary):
{_SCHEMA_EXAMPLE}

Input Text:
{text}
"""

    try:
        response = client.chat.completions.create(
            model=AI_EXTRACTION_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        content = response.choices[0].message.content or ""
    except Exception as error:
        logger.error("Extraction request failed: %s", error)
        return None

    parsed = _parse_with_repair(content)
    if parsed is None:
        return None

    return [entry for entry in parsed if isinstance(entry, dict)][:MAX_EXTRACTED_TRANSACTIONS]


if __name__ == "__main__":
    while True:
        input_text = input("Enter your transaction text: ")
        categories = ["Food", "Groceries", "Electronics", "Entertainment", "Transport", "Others"]
        transactions = extract_transactions(input_text, categories)
        print(transactions)
        cont = input("Do you want to enter another transaction? (yes/no): ").strip().lower()
        if cont != "yes":
            break
