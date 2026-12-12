from upstash_vector import Index
from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models
import os
from dotenv import load_dotenv
from app.models.transaction import Transaction
from app.models.category import Category
from sqlalchemy.orm import Session
import logging
from app.llm.ai_client import get_ai_client, AI_EMBEDDING_MODEL

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()

VECTOR_BACKEND = os.getenv("VECTOR_BACKEND", "upstash").lower()
EMBEDDING_DIMENSIONS = int(os.getenv("EMBEDDING_DIMENSIONS", "1536"))
QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "transactions")
UPSTASH_VECTOR_REST_URL = os.getenv("UPSTASH_VECTOR_REST_URL")
UPSTASH_VECTOR_REST_TOKEN = os.getenv("UPSTASH_VECTOR_REST_TOKEN")


def transaction_to_string(transaction: Transaction, db: Session) -> str:
    """
    Converts a Transaction object into a natural language string.
    Example: "On 2024-02-12, ₹450 was spent on Food via Lunch at office."
    """
    category = db.query(Category).filter(Category.id == transaction.category_id).first()
    category_name = category.name if category else "Unknown Category"

    if isinstance(transaction.date, str):
        transaction_date_str = transaction.date
    else:
        transaction_date_str = transaction.date.strftime("%Y-%m-%d")

    via_info = transaction.description if transaction.description else "transaction"
    return f"On {transaction_date_str}, ₹{transaction.amount:.0f} was spent on {category_name} via {via_info}."


class VectorStoreService:
    def __init__(self, db_session: Session):
        self.db = db_session
        self.ai_client = get_ai_client()
        self.backend = VECTOR_BACKEND

        if self.backend == "qdrant":
            if not QDRANT_API_KEY:
                raise ValueError("QDRANT_API_KEY is required when VECTOR_BACKEND=qdrant")
            self.qdrant = QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)
            self.collection = QDRANT_COLLECTION
            self._ensure_qdrant_collection()
        elif self.backend == "upstash":
            if not UPSTASH_VECTOR_REST_URL or not UPSTASH_VECTOR_REST_TOKEN:
                raise ValueError(
                    "UPSTASH_VECTOR_REST_URL and UPSTASH_VECTOR_REST_TOKEN are required "
                    "when VECTOR_BACKEND=upstash"
                )
            self.index = Index(
                url=UPSTASH_VECTOR_REST_URL,
                token=UPSTASH_VECTOR_REST_TOKEN,
            )
        else:
            raise ValueError(f"Unsupported VECTOR_BACKEND: {self.backend}")

    def _ensure_qdrant_collection(self) -> None:
        if not self.qdrant.collection_exists(self.collection):
            self.qdrant.create_collection(
                collection_name=self.collection,
                vectors_config=qdrant_models.VectorParams(
                    size=EMBEDDING_DIMENSIONS,
                    distance=qdrant_models.Distance.COSINE,
                ),
            )
            logger.info("Created Qdrant collection %s", self.collection)

        try:
            self.qdrant.create_payload_index(
                collection_name=self.collection,
                field_name="user_id",
                field_schema=qdrant_models.PayloadSchemaType.KEYWORD,
                wait=True,
            )
        except Exception as error:
            if "already exists" not in str(error).lower():
                logger.warning("Could not create Qdrant user_id index: %s", error)

    def _get_embeddings(self, texts: list[str]) -> list[list[float]]:
        response = self.ai_client.embeddings.create(
            model=AI_EMBEDDING_MODEL,
            input=texts,
        )
        ordered = sorted(response.data, key=lambda item: item.index)
        return [item.embedding for item in ordered]

    def _get_embedding(self, text: str) -> list[float]:
        return self._get_embeddings([text])[0]

    def _get_vector_id(self, transaction_id: int, user_id: str) -> str:
        return f"user_{user_id}_tx_{transaction_id}"

    def _upsert_transactions(self, transactions: list[Transaction], user_id: str) -> int:
        if not transactions:
            return 0

        documents = [transaction_to_string(transaction, self.db) for transaction in transactions]
        embeddings = self._get_embeddings(documents)

        if self.backend == "qdrant":
            points = [
                qdrant_models.PointStruct(
                    id=int(transaction.id),
                    vector=embedding,
                    payload={
                        "user_id": user_id,
                        "transaction_id": str(transaction.id),
                        "content": document,
                    },
                )
                for transaction, embedding, document in zip(transactions, embeddings, documents)
            ]
            self.qdrant.upsert(
                collection_name=self.collection,
                points=points,
                wait=True,
            )
        else:
            vectors = [
                {
                    "id": self._get_vector_id(transaction.id, user_id),
                    "vector": embedding,
                    "metadata": {
                        "user_id": user_id,
                        "transaction_id": str(transaction.id),
                        "content": document,
                    },
                }
                for transaction, embedding, document in zip(transactions, embeddings, documents)
            ]
            self.index.upsert(vectors=vectors)

        return len(transactions)

    def add_transaction_to_store(self, transaction: Transaction, user_id: str):
        try:
            self._upsert_transactions([transaction], user_id)
            logger.info(
                "Added to %s: user %s, transaction %s",
                self.backend,
                user_id,
                transaction.id,
            )
        except Exception as error:
            logger.error(
                "Error adding transaction %s for user %s to %s: %s",
                transaction.id,
                user_id,
                self.backend,
                error,
            )

    def add_transactions_to_store_batch(
        self,
        transactions: list[Transaction],
        user_id: str,
        batch_size: int = 100,
    ) -> int:
        total = 0
        for start in range(0, len(transactions), batch_size):
            batch = transactions[start : start + batch_size]
            total += self._upsert_transactions(batch, user_id)
            logger.info(
                "Reindexed %s/%s transactions for user %s into %s",
                total,
                len(transactions),
                user_id,
                self.backend,
            )
        return total

    def query_store(self, query: str, user_id: str, n_results: int = 5) -> list[str]:
        try:
            query_embedding = self._get_embedding(query)

            if self.backend == "qdrant":
                results = self.qdrant.query_points(
                    collection_name=self.collection,
                    query=query_embedding,
                    query_filter=qdrant_models.Filter(
                        must=[
                            qdrant_models.FieldCondition(
                                key="user_id",
                                match=qdrant_models.MatchValue(value=user_id),
                            )
                        ]
                    ),
                    limit=n_results,
                    with_payload=True,
                ).points
                return [
                    result.payload["content"]
                    for result in results
                    if result.payload and "content" in result.payload
                ]

            results = self.index.query(
                vector=query_embedding,
                top_k=n_results,
                include_metadata=True,
                filter=f"user_id = '{user_id}'",
            )
            return [
                result.metadata["content"]
                for result in results
                if result.metadata and "content" in result.metadata
            ]
        except Exception as error:
            logger.error(
                "Error querying %s for user %s with query '%s': %s",
                self.backend,
                user_id,
                query,
                error,
            )
            return []

    def update_transaction_in_store(self, transaction: Transaction, user_id: str):
        try:
            self._upsert_transactions([transaction], user_id)
            logger.info(
                "Updated in %s: user %s, transaction %s",
                self.backend,
                user_id,
                transaction.id,
            )
        except Exception as error:
            logger.error(
                "Error updating transaction %s for user %s in %s: %s",
                transaction.id,
                user_id,
                self.backend,
                error,
            )

    def delete_transaction_from_store(self, transaction_id: str, user_id: str):
        try:
            if self.backend == "qdrant":
                self.qdrant.delete(
                    collection_name=self.collection,
                    points_selector=qdrant_models.PointIdsList(
                        points=[int(transaction_id)]
                    ),
                    wait=True,
                )
            else:
                self.index.delete([self._get_vector_id(int(transaction_id), user_id)])
            logger.info(
                "Deleted from %s: user %s, transaction %s",
                self.backend,
                user_id,
                transaction_id,
            )
        except Exception as error:
            logger.error(
                "Error deleting transaction %s for user %s from %s: %s",
                transaction_id,
                user_id,
                self.backend,
                error,
            )

    def get_most_similar_transaction_id(self, query: str, user_id: str) -> str | None:
        try:
            query_embedding = self._get_embedding(query)

            if self.backend == "qdrant":
                results = self.qdrant.query_points(
                    collection_name=self.collection,
                    query=query_embedding,
                    query_filter=qdrant_models.Filter(
                        must=[
                            qdrant_models.FieldCondition(
                                key="user_id",
                                match=qdrant_models.MatchValue(value=user_id),
                            )
                        ]
                    ),
                    limit=1,
                    with_payload=True,
                ).points
                if results and results[0].payload:
                    return results[0].payload.get("transaction_id")
                return None

            results = self.index.query(
                vector=query_embedding,
                top_k=1,
                include_metadata=True,
                filter=f"user_id = '{user_id}'",
            )
            if results and results[0].metadata:
                return results[0].metadata.get("transaction_id")
            return None
        except Exception as error:
            logger.error(
                "Error getting similar transaction for user %s from %s: %s",
                user_id,
                self.backend,
                error,
            )
            return None
