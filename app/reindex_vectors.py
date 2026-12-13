"""
Rebuild Upstash Vector embeddings after changing the embedding model.

Run once after switching to OpenCode embeddings:
    python -m app.reindex_vectors
"""
import logging

from dotenv import load_dotenv

load_dotenv()

from app.db.session import SessionLocal
from app.models.transaction import Transaction
from app.services.vector_store_service import VectorStoreService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main() -> None:
    db = SessionLocal()
    try:
        vector_store = VectorStoreService(db_session=db)
        transactions = (
            db.query(Transaction).filter(
                Transaction.user_id.isnot(None),
                Transaction.deleted_at.is_(None),
            ).all()
        )

        by_user: dict[str, list[Transaction]] = {}
        for transaction in transactions:
            by_user.setdefault(str(transaction.user_id), []).append(transaction)

        logger.info(
            "Reindexing %s transactions across %s users",
            len(transactions),
            len(by_user),
        )

        total = 0
        for user_id, user_transactions in by_user.items():
            total += vector_store.add_transactions_to_store_batch(
                user_transactions, user_id
            )

        logger.info("Vector reindexing complete: %s transactions", total)
    finally:
        db.close()


if __name__ == "__main__":
    main()
