import json
import re
import datetime
import pytz
from app.llm.ai_client import get_ai_client, AI_EXTRACTION_MODEL

client = get_ai_client()


def extract_transactions(text, categories, source=None):
    # Set timezone to Indian Standard Time (IST)
    ist = pytz.timezone('Asia/Kolkata')
    today = datetime.datetime.now(ist).strftime('%Y-%m-%d')
    
    if source == "message":
        prompt = f"""
You are an expert financial assistant.

Today's date is {today}.

The following input is a **short transactional message** captured from a notification. These messages often lack context and full sentence structure. You must:
- Carefully analyze and interpret the information
- Infer the most probable **transaction category** from the following list: [{', '.join(categories)}]
- Do NOT create new categories or use 'Others'. Pick the closest relevant category only.
- Derive a concise, **human-readable description** for the transaction (e.g., "Jio Recharge", "Swiggy Food Order", "ATM Withdrawal").
- Extract the **amount** and the **transaction_date** (in YYYY-MM-DD format). If the date is missing or unclear, use today's date.
- Always assume the transaction_type is "create" unless there's a clear indication of an edit or cancellation.
- For any **credited** amount (e.g., salary, cashback, refund), infer an **income-related** category.
- If the message **does not clearly mention a credited or debited amount**, or it's not reasonably inferable as a financial transaction, **ignore it**.
- If the message includes phrases like "Not you? Call...", still treat it as a valid transaction **if an amount, direction (sent/credited/debited/txn etc..), and account reference are clearly present**.
- Do NOT include messages that mention OTPs, authentication codes, or similar security codes. Ignore any message that appears to be about OTPs or authentication.

IMPORTANT:
- The `category` must be exactly one of [{', '.join(categories)}] without any added labels like "(income)" or "(expense)" and no trailing spaces.
- Do not include messages that do not represent actual transactions (e.g., balance alerts, promo offers, authentication notifications, OTPs).
- Apply reasoning to determine whether the message is about a transaction. If **not**, respond like this:

[
  {{
    "is_transaction_message": false
  }}
]

Otherwise, return the transaction data in the following JSON format:

[
  {{
    "transaction_date": "2025-06-25",
    "description": "Jio Recharge",
    "category": "Communication",
    "amount": 448,
    "transaction_type": "create"
  }}
]

Input Notification:
{text}
"""
    else:
        prompt = f"""
You are an expert financial assistant.

Today's date is {today}.

The following input may contain minor transcription or spelling errors due to voice-to-text conversion (e.g., from Deepgram). Use contextual reasoning to correct such issues before extracting data.

Given the input text below, extract all transactions mentioned.  
For each transaction, extract:
- transaction_date (in YYYY-MM-DD format, if no date mentioned, use today's date),
- description (merchant or notes),
- category (choose one from: {', '.join(categories)}),
- amount (in numbers, Indian Rupees),
- transaction_type (infer one of: "create", "edit", "delete". Use "create" for new transactions, "edit" if the text indicates a modification, "delete" if the text indicates a removal/cancellation).

IMPORTANT:
- The category field must be **exactly** one of [{', '.join(categories)}] with no additional labels like '(income)' or '(expense)', and no trailing spaces.
- Do NOT use 'Others'.
- Do NOT invent new categories.
- If none match exactly, pick the closest appropriate one from the list.

Return a JSON array of transactions in the format:

[
  {{
    "transaction_date": "2025-06-07",
    "description": "Zomato order",
    "category": "Food",
    "amount": 500,
    "transaction_type": "create"
  }},
  ...
]

Input Text:
"""
        prompt += text + '\n"""'

    response = client.chat.completions.create(
        model=AI_EXTRACTION_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )

    try:
        content = response.choices[0].message.content or ""
        # Some models wrap JSON in markdown fences or add a short preamble.
        fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", content, re.IGNORECASE)
        candidate = fenced.group(1) if fenced else content
        first_array = candidate.find("[")
        last_array = candidate.rfind("]")
        if first_array != -1 and last_array > first_array:
            candidate = candidate[first_array : last_array + 1]

        parsed = json.loads(candidate.strip())
        if isinstance(parsed, dict):
            if isinstance(parsed.get("transactions"), list):
                return parsed["transactions"]
            return [parsed]
        return parsed
    except Exception as e:
        print("Failed to parse JSON:", e)
        print("Raw response:", response.choices[0].message.content)
        return None


# Example usage:
if __name__ == "__main__":
    while True:
        input_text = input("Enter your transaction text: ")
        categories = ["Food", "Groceries", "Electronics", "Entertainment", "Transport", "Others"]
        transactions = extract_transactions(input_text, categories)
        print(transactions)
        cont = input("Do you want to enter another transaction? (yes/no): ").strip().lower()
        if cont != "yes":
            break
