# Service for AI extraction and transaction creation
from app.models.transaction import Transaction
from app.models.category import Category
from app.db.session import SessionLocal # This import might be unused if not used elsewhere in the file.
from sqlalchemy.orm import Session as OrmSession
# from app.schemas.transaction import TransactionCreate # This import seems unused based on the provided code.
from typing import List
from app.llm.ai_extraction_openai import extract_transactions
from app.services.vector_store_service import VectorStoreService # New import
import logging
import datetime # Import datetime for date conversion
import re

logger = logging.getLogger(__name__)

class AIExtractionService:
    def __init__(self, db: OrmSession):
        self.db = db
        self.vector_store_service = VectorStoreService(db_session=db)
        from app.services.upstash_search_service import UpstashSearchService
        self.upstash_search_service = UpstashSearchService()

    def get_user_categories(self, user_id: int) -> List[Category]:
        return self.db.query(Category).filter(Category.user_id == user_id).all()

    def get_category_id_by_name(self, user_id: int, name: str, is_default_fallback: bool = True) -> int: # Should return int or None
        cat = self.db.query(Category).filter(Category.user_id == user_id, Category.name == name).first()
        if cat:
            return cat.id

        if is_default_fallback:
            cat = self.db.query(Category).filter(Category.is_default == True, Category.name == name).first()
            if cat:
                return cat.id
        return None # Explicitly return None if not found

    def create_transactions_from_text(self, text: str, user_id: int, source: str = None):
        user_specific_categories = self.get_user_categories(user_id)
        category_names = [c.name for c in user_specific_categories]

        if not category_names:
            default_categories = self.db.query(Category).filter(Category.is_default == True).all()
            category_names.extend([c.name for c in default_categories])
            if category_names:
                 logger.info(f"User {user_id} has no specific categories, using default categories for extraction: {category_names}")

        if not category_names:
            logger.warning(f"No categories available (user-specific or default) for extraction for user {user_id}. Cannot proceed.")
            return []

        extracted_data = extract_transactions(text, category_names, source=source)
        results = []

        if not extracted_data:
            logger.info(f"No transactions extracted from text for user {user_id}.")
            return []

        for t_data in extracted_data:
            if isinstance(t_data, dict) and t_data.get("is_transaction_message") is False:
                results.append({"message": "Not a transaction message", "text": text})
                continue
            transaction_type = t_data.get('transaction_type', 'create')
            category_name = t_data.get('category')
            if category_name:
                category_name = re.sub(
                    r"\s*\((income|expense)\)\s*$",
                    "",
                    str(category_name),
                    flags=re.IGNORECASE,
                ).strip()
            if not category_name:
                logger.warning(f"Skipping transaction due to missing category name in extracted data for user {user_id}: {t_data}")
                continue

            cat_id = self.get_category_id_by_name(user_id, category_name, is_default_fallback=False)
            if not cat_id:
                cat_id = self.get_category_id_by_name(user_id, category_name, is_default_fallback=True)
            if not cat_id:
                logger.warning(f"Skipping transaction for user {user_id}. Category '{category_name}' not found. Data: {t_data}")
                continue

            try:
                amount = float(t_data['amount'])
                transaction_date_str = t_data.get('transaction_date')
                if transaction_date_str:
                    transaction_date = datetime.datetime.strptime(transaction_date_str, '%Y-%m-%d').date()
                else:
                    transaction_date = datetime.date.today()

                if transaction_type in ["edit", "delete"]:
                    # 1. Query vector DB for the most relevant transaction and get its ID
                    query_string = t_data.get('description', '')
                    matched_docs = self.vector_store_service.query_store(query_string, str(user_id), n_results=1)
                    if not matched_docs:
                        logger.warning(f"No matching transaction found in vector DB for user {user_id} to {transaction_type}. Data: {t_data}")
                        continue
                    # Get the transaction ID from the vector DB (ids are stored as string)
                    collection = self.vector_store_service.get_or_create_collection(str(user_id))
                    results_vec = collection.query(query_texts=[query_string], n_results=1)
                    matched_ids = results_vec.get('ids', [[]])[0]
                    if not matched_ids:
                        logger.warning(f"No matching transaction ID found in vector DB for user {user_id} to {transaction_type}. Data: {t_data}")
                        continue
                    matched_id = matched_ids[0]
                    # 2. Edit or delete in SQL DB
                    transaction_obj = self.db.query(Transaction).filter(Transaction.id == int(matched_id)).first()
                    if not transaction_obj:
                        logger.warning(f"Transaction ID {matched_id} not found in SQL DB for user {user_id} to {transaction_type}.")
                        continue
                    if transaction_type == "edit":
                        transaction_obj.amount = amount
                        transaction_obj.description = t_data.get('description')
                        transaction_obj.date = transaction_date
                        transaction_obj.category_id = cat_id
                        self.db.commit()
                        self.db.refresh(transaction_obj)
                        # Update vector DB
                        self.vector_store_service.update_transaction_in_store(transaction_obj, str(user_id))
                        # Sync to Upstash Search
                        try:
                            self.upstash_search_service.upsert_transaction(transaction_obj)
                        except Exception as e_us:
                            logger.error(f"Failed to upsert transaction {transaction_obj.id} to Upstash Search for user {user_id}: {e_us}")
                        results.append(transaction_obj)
                    elif transaction_type == "delete":
                        self.db.delete(transaction_obj)
                        self.db.commit()
                        # Remove from vector DB
                        self.vector_store_service.delete_transaction_from_store(matched_id, str(user_id))
                        # Remove from Upstash Search
                        try:
                            self.upstash_search_service.delete_transaction(matched_id)
                        except Exception as e_us:
                            logger.error(f"Failed to delete transaction {matched_id} from Upstash Search for user {user_id}: {e_us}")
                        logger.info(f"Transaction {matched_id} deleted for user {user_id} from both SQL, vector DB, and Upstash Search.")
                    continue  # Skip to next t_data
                else:
                    # CREATE: Insert into SQL DB, then add to vector DB (current behavior)
                    new_transaction = Transaction(
                        amount=amount,
                        description=t_data.get('description'),
                        date=transaction_date,
                        category_id=cat_id,
                        user_id=user_id
                    )
                    self.db.add(new_transaction)
                    self.db.commit()
                    self.db.refresh(new_transaction)
                    logger.info(f"Transaction {new_transaction.id} created in DB for user {user_id}.")
                    try:
                        self.vector_store_service.add_transaction_to_store(new_transaction, str(user_id))
                    except Exception as e_vs:
                        logger.error(f"CRITICAL: Failed to add transaction {new_transaction.id} to vector store for user {user_id} after DB commit: {e_vs}. Data might be inconsistent.")
                    # Sync to Upstash Search
                    try:
                        self.upstash_search_service.upsert_transaction(new_transaction)
                    except Exception as e_us:
                        logger.error(f"Failed to upsert transaction {new_transaction.id} to Upstash Search for user {user_id}: {e_us}")
                    results.append(new_transaction)
            except ValueError as ve:
                logger.error(f"ValueError processing transaction data for user {user_id}. Data: {t_data}. Error: {ve}")
                self.db.rollback()
            except Exception as e_db:
                logger.error(f"Error creating transaction in DB for user {user_id}. Data: {t_data}. Error: {e_db}")
                self.db.rollback()

        return results
