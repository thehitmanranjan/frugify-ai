import openai
import os
from dotenv import load_dotenv
import datetime
import pytz

# Load environment variables from .env file
load_dotenv()

# Fetch OpenAI API key from environment variable
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY not found in environment variables. Please set it in your .env file.")

client = openai.OpenAI(api_key=OPENAI_API_KEY)


def extract_transactions(text, categories):
    # Set timezone to Indian Standard Time (IST)
    ist = pytz.timezone('Asia/Kolkata')
    today = datetime.datetime.now(ist).strftime('%Y-%m-%d')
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
- transaction_type (infer one of: \"create\", \"edit\", \"delete\". Use \"create\" for new transactions, \"edit\" if the text indicates a modification, \"delete\" if the text indicates a removal/cancellation).

IMPORTANT: The category field must be one of [{', '.join(categories)}]. Do NOT use 'Others'. Do NOT invent new categories. If none match exactly, pick the closest match from the list.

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
        model="gpt-4.1-nano",
        messages=[{"role": "user", "content": prompt}],
        temperature=0
    )

    import json
    try:
        transactions_json = response.choices[0].message.content
        return json.loads(transactions_json)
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
