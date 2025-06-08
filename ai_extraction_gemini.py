import datetime
import google.generativeai as genai

# Set up Gemini
genai.configure(api_key="YOUR_GEMINI_API_KEY")
model = genai.GenerativeModel("gemini-pro")

def extract_transactions(text, categories):
    today = datetime.date.today().isoformat()

    prompt = f"""
You are a financial assistant.

Extract all transactions mentioned in the text below.
Each transaction should include:
- transaction_date (format YYYY-MM-DD; if not given, assume today's date: {today})
- description (merchant or keywords)
- category (choose from: {', '.join(categories)})
- amount (in Indian Rupees)

Output a valid JSON array with this structure:
[
  {{
    "transaction_date": "YYYY-MM-DD",
    "description": "merchant or notes",
    "category": "category name",
    "amount": 1234
  }}
]

Text:
\"\"\"
{text}
\"\"\"
"""

    response = model.generate_content(prompt)

    try:
        import json
        result = response.text.strip().split("```")[-1]  # In case it returns code block
        return json.loads(result)
    except Exception as e:
        print("Parsing Error:", e)
        print("Raw Output:", response.text)
        return None


# Example
user_input = "Today I spent 500 rupees on food at Zomato and 300 on groceries at Big Bazaar."
categories = ["Food", "Groceries", "Transport", "Entertainment", "Electronics", "Others"]

result = extract_transactions(user_input, categories)
print(result)
