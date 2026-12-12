import os
import logging
from datetime import datetime

import meilisearch
from dotenv import load_dotenv
from upstash_search import Search

load_dotenv()

logger = logging.getLogger(__name__)

SEARCH_BACKEND = os.getenv("SEARCH_BACKEND", "upstash").lower()
MEILISEARCH_URL = os.getenv("MEILISEARCH_URL", "http://127.0.0.1:7700")
MEILISEARCH_API_KEY = os.getenv("MEILISEARCH_API_KEY")
MEILISEARCH_INDEX = os.getenv("MEILISEARCH_INDEX", "transactions")
UPSTASH_SEARCH_URL = os.getenv("UPSTASH_SEARCH_REST_URL")
UPSTASH_SEARCH_TOKEN = os.getenv("UPSTASH_SEARCH_REST_TOKEN")
UPSTASH_SEARCH_INDEX = "transactions"


class SearchIndexService:
    def __init__(self):
        self.backend = SEARCH_BACKEND

        if self.backend == "meilisearch":
            if not MEILISEARCH_API_KEY:
                raise ValueError(
                    "MEILISEARCH_API_KEY is required when SEARCH_BACKEND=meilisearch"
                )
            self.client = meilisearch.Client(MEILISEARCH_URL, MEILISEARCH_API_KEY)
            self.index = self.client.index(MEILISEARCH_INDEX)
        elif self.backend == "upstash":
            if not UPSTASH_SEARCH_URL or not UPSTASH_SEARCH_TOKEN:
                raise ValueError(
                    "UPSTASH_SEARCH_REST_URL and UPSTASH_SEARCH_REST_TOKEN are "
                    "required when SEARCH_BACKEND=upstash"
                )
            self.client = Search(url=UPSTASH_SEARCH_URL, token=UPSTASH_SEARCH_TOKEN)
            self.index = self.client.index(UPSTASH_SEARCH_INDEX)
        else:
            raise ValueError(f"Unsupported SEARCH_BACKEND: {self.backend}")

    def upsert_transaction(self, transaction):
        content = self._transaction_content(transaction)
        document = self._build_document(content)

        if self.backend == "meilisearch":
            task = self.index.add_documents([document], primary_key="id")
            self._wait_for_task(task, f"index transaction {content['id']}")
            return

        self.index.upsert(
            documents=[
                {
                    "id": document["id"],
                    "content": content,
                    "metadata": {
                        "summary": document["summary"],
                        "searchableText": document["searchableText"],
                    },
                }
            ]
        )

    def delete_transaction(self, transaction_id, user_id):
        document_id = f"transaction_{transaction_id}_user_{user_id}"

        if self.backend == "meilisearch":
            task = self.index.delete_document(document_id)
            self._wait_for_task(task, f"delete transaction {transaction_id}")
            return

        self.index.delete(ids=[document_id])

    def _wait_for_task(self, task, description):
        task_uid = getattr(task, "task_uid", None) or getattr(task, "uid", None)
        if task_uid is None:
            return

        try:
            result = self.client.wait_for_task(task_uid, timeout_in_ms=10000)
            status = getattr(result, "status", None)
            if status == "failed":
                logger.error("Meilisearch task failed while trying to %s: %s", description, result)
        except Exception as error:
            logger.error("Meilisearch task wait failed while trying to %s: %s", description, error)

    def _transaction_content(self, transaction):
        amount = float(transaction.amount) if transaction.amount is not None else 0.0
        category_id = (
            int(transaction.category_id)
            if transaction.category_id is not None
            else None
        )
        category_name = (
            transaction.category.name
            if transaction.category and transaction.category.name
            else None
        )
        user_id = int(transaction.user_id) if transaction.user_id is not None else None
        description = (
            str(transaction.description) if transaction.description is not None else ""
        )
        date_str = str(transaction.date)
        if "T" in date_str:
            date_str = date_str.split("T")[0]
        elif " " in date_str:
            date_str = date_str.split(" ")[0]

        return {
            "id": transaction.id,
            "amount": amount,
            "description": description,
            "date": date_str,
            "categoryId": category_id,
            "categoryName": category_name,
            "userId": user_id,
        }

    def _build_document(self, content):
        summary = self._create_summary(content)
        searchable_text = self._create_searchable_text(content)
        return {
            "id": f"transaction_{content['id']}_user_{content['userId']}",
            "transactionId": content["id"],
            "amount": content["amount"],
            "description": content["description"],
            "date": content["date"],
            "categoryId": content["categoryId"],
            "categoryName": content["categoryName"],
            "userId": content["userId"],
            "summary": summary,
            "searchableText": searchable_text,
        }

    def _create_searchable_text(self, transaction):
        parts = [
            transaction.get("description", ""),
            f"amount {transaction.get('amount', 0)}",
            f"₹{transaction.get('amount', 0)}",
            f"date {transaction.get('date', '')}",
            transaction.get(
                "categoryName", f"category {transaction.get('categoryId', '')}"
            ),
        ]
        amount = transaction.get("amount", 0)
        if amount > 1000:
            parts += ["expensive", "high amount", "large expense"]
        elif amount < 100:
            parts += ["cheap", "small amount", "minor expense"]
        try:
            transaction_date = datetime.strptime(
                transaction.get("date", ""), "%Y-%m-%d"
            )
            parts += [transaction_date.strftime("%B"), str(transaction_date.year)]
        except Exception:
            pass
        return " ".join([str(part).lower() for part in parts if part])

    def _create_summary(self, transaction):
        amount = f"₹{transaction.get('amount', 0)}"
        try:
            date = datetime.strptime(
                transaction.get("date", ""), "%Y-%m-%d"
            ).strftime("%d-%m-%Y")
        except Exception:
            date = transaction.get("date", "")
        description = transaction.get("description", "No description")
        category = transaction.get(
            "categoryName", f"Category {transaction.get('categoryId', '')}"
        )
        return f"{amount} spent on {description} in {category} on {date}"
