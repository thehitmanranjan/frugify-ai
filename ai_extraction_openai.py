import openai
import os

# Set your OpenAI API key
client = openai.OpenAI(api_key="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")


def extract_transactions(text, categories):
    prompt = f"""
You are an expert financial assistant.

Given the input text below, extract all transactions mentioned.  
For each transaction, extract:
- transaction_date (in YYYY-MM-DD format, if no date mentioned, use today's date),
- description (merchant or notes),
- category (choose one from: {', '.join(categories)}),
- amount (in numbers, Indian Rupees).

Return a JSON array of transactions in the format:

[
  {{
    "transaction_date": "2025-06-07",
    "description": "Zomato order",
    "category": "Food",
    "amount": 500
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