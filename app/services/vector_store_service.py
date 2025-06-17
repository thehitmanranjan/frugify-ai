import chromadb
from chromadb.utils import embedding_functions
import os
from dotenv import load_dotenv
from app.models.transaction import Transaction
from app.models.category import Category
from sqlalchemy.orm import Session
import logging

# Configure basic logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Load environment variables from .env file
load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY not found in environment variables.")

# Cloud ChromaDB configuration
CHROMA_CLOUD_HOST = os.getenv("CHROMA_CLOUD_HOST")  # e.g., 'https://api.chroma.com' or your cloud endpoint
CHROMA_CLOUD_API_KEY = os.getenv("CHROMA_CLOUD_API_KEY")  # Optional, if your cloud instance requires auth
if not CHROMA_CLOUD_HOST:
    raise ValueError("CHROMA_CLOUD_HOST not found in environment variables.")


def transaction_to_string(transaction: Transaction, db: Session) -> str:
    """
    Converts a Transaction object into a natural language string.
    Example: "On 2024-02-12, ₹450 was spent on Food via Lunch at office."
    """
    category = db.query(Category).filter(Category.id == transaction.category_id).first()
    category_name = category.name if category else "Unknown Category"

    transaction_date_str = transaction.date.strftime('%Y-%m-%d')

    via_info = transaction.description if transaction.description else "transaction"

    return f"On {transaction_date_str}, ₹{transaction.amount:.0f} was spent on {category_name} via {via_info}."


class VectorStoreService:
    def __init__(self, db_session: Session):
        # Use HttpClient for ChromaDB Cloud
        client_kwargs = {"host": CHROMA_CLOUD_HOST}
        if CHROMA_CLOUD_API_KEY:
            client_kwargs["headers"] = {"Authorization": f"Bearer {CHROMA_CLOUD_API_KEY}"}
        self.client = chromadb.HttpClient(**client_kwargs)
        try:
            self.openai_ef = embedding_functions.OpenAIEmbeddingFunction(
                api_key=OPENAI_API_KEY,
                model_name="text-embedding-ada-002"
            )
        except Exception as e:
            logger.error(f"Failed to initialize OpenAIEmbeddingFunction: {e}")
            raise
        self.db = db_session

    def get_or_create_collection(self, user_id: str):
        collection_name = f"user_{user_id}_transactions"
        try:
            # Check if an embedding function is associated with the client/collection object if necessary
            # For chromadb.utils.embedding_functions, it's passed at collection creation/get
            return self.client.get_or_create_collection(name=collection_name, embedding_function=self.openai_ef)
        except Exception as e:
            logger.error(f"Failed to get or create collection for user {user_id}: {e}")
            # Handle this error appropriately, e.g., by raising it or returning None
            raise

    def add_transaction_to_store(self, transaction: Transaction, user_id: str):
        if not self.openai_ef: # Check if embedding function was initialized
            logger.error("OpenAIEmbeddingFunction not available. Cannot add transaction to store.")
            return

        try:
            collection = self.get_or_create_collection(user_id) # This will use self.openai_ef
            doc_string = transaction_to_string(transaction, self.db)

            collection.add(
                documents=[doc_string],
                ids=[str(transaction.id)]
            )
            logger.info(f"Added to Chroma: User {user_id}, TX_ID {transaction.id}: {doc_string}")
        except Exception as e:
            logger.error(f"Error adding transaction {transaction.id} for user {user_id} to Chroma: {e}")
            # Decide on error handling: re-raise, log and continue, etc.

    def query_store(self, query: str, user_id: str, n_results: int = 5) -> list[str]:
        if not self.openai_ef: # Check if embedding function was initialized
            logger.error("OpenAIEmbeddingFunction not available. Cannot query store.")
            return []

        try:
            collection = self.get_or_create_collection(user_id) # This will use self.openai_ef
            results = collection.query(
                query_texts=[query],
                n_results=n_results
            )
            # Ensure 'documents' key exists and it's not empty
            return results['documents'][0] if results.get('documents') and results['documents'] else []
        except Exception as e:
            logger.error(f"Error querying Chroma for user {user_id} with query '{query}': {e}")
            return []

if __name__ == '__main__':
    logger.info("VectorStoreService and transaction_to_string defined.")
    # Example usage placeholder, see previous thought block for a more detailed example.
    # Remember to setup DB and .env for standalone testing.
