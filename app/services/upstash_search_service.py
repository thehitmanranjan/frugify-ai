from upstash_search import Search
import os
from dotenv import load_dotenv

load_dotenv()

UPSTASH_SEARCH_URL = os.getenv("UPSTASH_SEARCH_REST_URL")
UPSTASH_SEARCH_TOKEN = os.getenv("UPSTASH_SEARCH_REST_TOKEN")
print(f"UPSTASH_SEARCH_URL: {UPSTASH_SEARCH_URL}")
print(f"UPSTASH_SEARCH_TOKEN: {UPSTASH_SEARCH_TOKEN}")
UPSTASH_SEARCH_INDEX = "transactions"

class UpstashSearchService:
    def __init__(self):
        self.client = Search(
            url=UPSTASH_SEARCH_URL,
            token=UPSTASH_SEARCH_TOKEN,
        )
        self.index = self.client.index(UPSTASH_SEARCH_INDEX)

    def upsert_transaction(self, transaction):
        # Ensure all values are JSON serializable and add required fields
        amount = float(transaction.amount) if transaction.amount is not None else 0.0
        category_id = int(transaction.category_id) if transaction.category_id is not None else None
        category_name = transaction.category.name if transaction.category and transaction.category.name else None
        user_id = int(transaction.user_id) if transaction.user_id is not None else None
        description = str(transaction.description) if transaction.description is not None else ""
        # Only keep date part (YYYY-MM-DD)
        date_str = str(transaction.date)
        if "T" in date_str:
            date_str = date_str.split("T")[0]
        elif " " in date_str:
            date_str = date_str.split(" ")[0]
        # Fix: Always set actual category name, fallback to empty string if not provided
        content = {
            "id": transaction.id,
            "amount": amount,
            "description": description,
            "date": date_str,
            "categoryId": category_id,
            "categoryName": category_name,
            "userId": user_id,
        }
        # Compose summary
        summary = self.create_summary(content)
        # Compose searchableText
        searchable_text = self.create_searchable_text(content)
        doc = {
            "id": f"transaction_{transaction.id}_user_{user_id}",
            "content": content,
            "metadata": {
                "summary": summary,
                "searchableText": searchable_text
            }
        }
        self.index.upsert(documents=[doc])

    def create_searchable_text(self, transaction):
        parts = [
            transaction.get("description", ""),
            f"amount {transaction.get('amount', 0)}",
            f"₹{transaction.get('amount', 0)}",
            f"date {transaction.get('date', '')}",
            transaction.get("categoryName", f"category {transaction.get('categoryId', '')}"),
        ]
        # Add common search terms based on amount ranges
        amt = transaction.get('amount', 0)
        if amt > 1000:
            parts += ["expensive", "high amount", "large expense"]
        elif amt < 100:
            parts += ["cheap", "small amount", "minor expense"]
        # Add date-based terms
        try:
            from datetime import datetime
            transaction_date = datetime.strptime(transaction.get('date', ''), '%Y-%m-%d')
            month = transaction_date.strftime('%B')
            year = transaction_date.year
            parts += [month, str(year)]
        except Exception:
            pass
        return " ".join([str(p).lower() for p in parts if p])

    def create_summary(self, transaction):
        amount = f"₹{transaction.get('amount', 0)}"
        try:
            from datetime import datetime
            date = datetime.strptime(transaction.get('date', ''), '%Y-%m-%d').strftime('%d-%m-%Y')
        except Exception:
            date = transaction.get('date', '')
        description = transaction.get('description', 'No description')
        category = transaction.get('categoryName', f"Category {transaction.get('categoryId', '')}")
        return f"{amount} spent on {description} in {category} on {date}"

    def delete_transaction(self, transaction_id, user_id):
        self.index.delete(ids=[f"transaction_{transaction_id}_user_{user_id}"])
