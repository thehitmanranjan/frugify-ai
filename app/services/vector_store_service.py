from upstash_vector import Index
import os
from dotenv import load_dotenv
from app.models.transaction import Transaction
from app.models.category import Category
from sqlalchemy.orm import Session
import logging
from openai import OpenAI

# Configure basic logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Load environment variables from .env file
load_dotenv()
UPSTASH_VECTOR_REST_URL = os.getenv("UPSTASH_VECTOR_REST_URL")
UPSTASH_VECTOR_REST_TOKEN = os.getenv("UPSTASH_VECTOR_REST_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not UPSTASH_VECTOR_REST_URL or not UPSTASH_VECTOR_REST_TOKEN:
    raise ValueError("UPSTASH_VECTOR_REST_URL and UPSTASH_VECTOR_REST_TOKEN must be set in environment variables.")

if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY not found in environment variables.")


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
        transaction_date_str = transaction.date.strftime('%Y-%m-%d')

    via_info = transaction.description if transaction.description else "transaction"

    return f"On {transaction_date_str}, ₹{transaction.amount:.0f} was spent on {category_name} via {via_info}."


class VectorStoreService:
    def __init__(self, db_session: Session):
        try:
            self.index = Index(url=UPSTASH_VECTOR_REST_URL, token=UPSTASH_VECTOR_REST_TOKEN)
            self.openai_client = OpenAI(api_key=OPENAI_API_KEY)
        except Exception as e:
            logger.error(f"Failed to initialize Upstash Vector Index or OpenAI client: {e}")
            raise
        self.db = db_session

    def _get_embedding(self, text: str) -> list[float]:
        """Generate embedding using OpenAI API"""
        try:
            response = self.openai_client.embeddings.create(
                model="text-embedding-ada-002",
                input=text
            )
            return response.data[0].embedding
        except Exception as e:
            logger.error(f"Error generating embedding: {e}")
            raise

    def _get_vector_id(self, transaction_id: int, user_id: str) -> str:
        """Generate a unique vector ID for the transaction"""
        return f"user_{user_id}_tx_{transaction_id}"

    def add_transaction_to_store(self, transaction: Transaction, user_id: str):
        try:
            doc_string = transaction_to_string(transaction, self.db)
            embedding = self._get_embedding(doc_string)
            vector_id = self._get_vector_id(transaction.id, user_id)
            
            self.index.upsert(
                vectors=[
                    {
                        "id": vector_id,
                        "vector": embedding,
                        "metadata": {
                            "user_id": user_id,
                            "transaction_id": str(transaction.id),
                            "content": doc_string
                        }
                    }
                ]
            )
            logger.info(f"Added to Upstash Vector: User {user_id}, TX_ID {transaction.id}: {doc_string}")
        except Exception as e:
            logger.error(f"Error adding transaction {transaction.id} for user {user_id} to Upstash Vector: {e}")

    def query_store(self, query: str, user_id: str, n_results: int = 5) -> list[str]:
        try:
            query_embedding = self._get_embedding(query)
            
            results = self.index.query(
                vector=query_embedding,
                top_k=n_results,
                include_metadata=True,
                filter=f"user_id = '{user_id}'"
            )
            
            # Extract content from metadata
            documents = []
            for result in results:
                if result.metadata and 'content' in result.metadata:
                    documents.append(result.metadata['content'])
            
            return documents
        except Exception as e:
            logger.error(f"Error querying Upstash Vector for user {user_id} with query '{query}': {e}")
            return []

    def update_transaction_in_store(self, transaction: Transaction, user_id: str):
        """
        Updates an existing transaction in the vector store by upserting with the same ID.
        """
        try:
            doc_string = transaction_to_string(transaction, self.db)
            embedding = self._get_embedding(doc_string)
            vector_id = self._get_vector_id(transaction.id, user_id)
            
            self.index.upsert(
                vectors=[
                    {
                        "id": vector_id,
                        "vector": embedding,
                        "metadata": {
                            "user_id": user_id,
                            "transaction_id": str(transaction.id),
                            "content": doc_string
                        }
                    }
                ]
            )
            logger.info(f"Updated in Upstash Vector: User {user_id}, TX_ID {transaction.id}: {doc_string}")
        except Exception as e:
            logger.error(f"Error updating transaction {transaction.id} for user {user_id} in Upstash Vector: {e}")

    def delete_transaction_from_store(self, transaction_id: str, user_id: str):
        """
        Deletes a transaction from the vector store for the given user and transaction ID.
        """
        try:
            vector_id = self._get_vector_id(int(transaction_id), user_id)
            self.index.delete([vector_id])
            logger.info(f"Deleted from Upstash Vector: User {user_id}, TX_ID {transaction_id}")
        except Exception as e:
            logger.error(f"Error deleting transaction {transaction_id} for user {user_id} from Upstash Vector: {e}")

    def get_most_similar_transaction_id(self, query: str, user_id: str) -> str:
        """
        Get the transaction ID of the most similar transaction for edit/delete operations
        """
        try:
            query_embedding = self._get_embedding(query)
            
            results = self.index.query(
                vector=query_embedding,
                top_k=1,
                include_metadata=True,
                filter=f"user_id = '{user_id}'"
            )
            
            if results and results[0].metadata and 'transaction_id' in results[0].metadata:
                return results[0].metadata['transaction_id']
            return None
        except Exception as e:
            logger.error(f"Error getting most similar transaction ID for user {user_id} with query '{query}': {e}")
            return None

if __name__ == '__main__':
    logger.info("VectorStoreService and transaction_to_string defined.")
    # Example usage placeholder, see previous thought block for a more detailed example.
    # Remember to setup DB and .env for standalone testing.