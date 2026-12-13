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
        from app.services.search_index_service import SearchIndexService
        self.search_index_service = SearchIndexService()

    def get_user_categories(self, user_id: int) -> List[Category]:
        return self.db.query(Category).filter(Category.user_id == user_id).all()

    def get_category_id_by_name(self, user_id: int, name: str, is_default_fallback: bool = True) -> int: # Should return int or None
        target = (name or "").strip().lower()
        if not target:
            return None

        user_categories = self.db.query(Category).filter(Category.user_id == user_id).all()
        for category in user_categories:
            if (category.name or "").strip().lower() == target:
                return category.id

        if is_default_fallback:
            default_categories = self.db.query(Category).filter(Category.is_default == True).all()
            for category in default_categories:
                if (category.name or "").strip().lower() == target:
                    return category.id
        return None # Explicitly return None if not found

    @staticmethod
    def _parse_amount(value):
        if value is None:
            return None
        try:
            cleaned = re.sub(r"[^0-9.\-]", "", str(value))
            amount = float(cleaned)
        except (TypeError, ValueError):
            return None
        if amount <= 0:
            return None
        return amount

    @staticmethod
    def _parse_date(value):
        if isinstance(value, datetime.datetime):
            return value.date()
        if isinstance(value, datetime.date):
            return value

        if value:
            text = str(value).strip()
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
                try:
                    return datetime.datetime.strptime(text[:10], fmt).date()
                except ValueError:
                    continue
            try:
                return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).date()
            except ValueError:
                pass

        return datetime.date.today()

    @staticmethod
    def _merge_inline_corrections(entries):
        """Fold "create X then edit X" into one create with the corrected values."""
        creates = {}
        for entry in entries:
            action = str(entry.get("transaction_type") or "create").strip().lower()
            if action != "create":
                continue
            key = str(entry.get("description") or "").strip().lower()
            if key:
                creates[key] = entry

        merged = []
        for entry in entries:
            action = str(entry.get("transaction_type") or "create").strip().lower()
            if action == "edit":
                key = str(entry.get("description") or "").strip().lower()
                target = creates.get(key)
                if target is not None:
                    for field in ("amount", "transaction_date", "category", "description"):
                        value = entry.get(field)
                        if value not in (None, ""):
                            target[field] = value
                    logger.info("Merged inline correction into create: %s", target)
                    continue
            merged.append(entry)
        return merged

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
        seen_creates = set()

        if extracted_data:
            extracted_data = self._merge_inline_corrections(extracted_data)

        if not extracted_data:
            logger.info(f"No transactions extracted from text for user {user_id}.")
            return []

        for t_data in (extracted_data or [])[:20]:
            if not isinstance(t_data, dict):
                continue
            if t_data.get("is_transaction_message") is False:
                results.append({"message": "Not a transaction message", "text": text})
                continue

            action = str(t_data.get("transaction_type") or "create").strip().lower()
            if action not in {"create", "edit", "delete"}:
                action = "create"

            description = (str(t_data.get("description") or "").strip())[:200] or None

            amount = None
            if action != "delete":
                amount = self._parse_amount(t_data.get("amount"))
                if amount is None:
                    logger.warning(
                        f"Skipping {action} with missing or invalid amount for user {user_id}: {t_data}"
                    )
                    continue

            date_provided = bool(t_data.get("transaction_date") or t_data.get("date"))
            transaction_date = (
                self._parse_date(t_data.get("transaction_date") or t_data.get("date"))
                if date_provided
                else None
            )
            if action == "create" and transaction_date is None:
                transaction_date = datetime.date.today()

            category_name = t_data.get("category")
            if category_name:
                category_name = re.sub(
                    r"\s*\((income|expense)\)\s*$",
                    "",
                    str(category_name),
                    flags=re.IGNORECASE,
                ).strip()

            cat_id = None
            if category_name:
                cat_id = self.get_category_id_by_name(user_id, category_name, is_default_fallback=False)
                if not cat_id:
                    cat_id = self.get_category_id_by_name(user_id, category_name, is_default_fallback=True)

            if action == "create":
                if not cat_id:
                    logger.warning(
                        f"Skipping create with unknown category '{category_name}' for user {user_id}: {t_data}"
                    )
                    continue

                dedupe_key = (
                    transaction_date.isoformat() if transaction_date else "",
                    round(amount, 2),
                    (description or "").lower(),
                    cat_id,
                )
                if dedupe_key in seen_creates:
                    logger.info(f"Skipping duplicate extracted transaction for user {user_id}: {t_data}")
                    continue
                seen_creates.add(dedupe_key)

            if action in {"edit", "delete"} and not description:
                logger.warning(
                    f"Skipping {action} without a description for user {user_id}: {t_data}"
                )
                continue

            try:
                now = datetime.datetime.now(datetime.timezone.utc)

                if action in {"edit", "delete"}:
                    # 1. Find the most relevant transaction in the vector store.
                    matched_id = self.vector_store_service.get_most_similar_transaction_id(
                        description, str(user_id)
                    )
                    if not matched_id:
                        logger.warning(
                            f"No matching transaction found in vector store for user {user_id} to {action}. Data: {t_data}"
                        )
                        continue

                    # 2. Edit or delete in SQL DB, scoped to the same user.
                    transaction_obj = self.db.query(Transaction).filter(
                        Transaction.id == int(matched_id),
                        Transaction.user_id == user_id,
                        Transaction.deleted_at.is_(None),
                    ).first()
                    if not transaction_obj:
                        logger.warning(
                            f"Transaction ID {matched_id} not found for user {user_id} to {action}."
                        )
                        continue

                    if action == "edit":
                        transaction_obj.amount = amount
                        if description:
                            transaction_obj.description = description
                        if transaction_date is not None:
                            transaction_obj.date = transaction_date
                        if cat_id:
                            transaction_obj.category_id = cat_id
                        transaction_obj.updated_at = now
                        self.db.commit()
                        self.db.refresh(transaction_obj)
                        self.vector_store_service.update_transaction_in_store(transaction_obj, str(user_id))
                        try:
                            self.search_index_service.upsert_transaction(transaction_obj)
                        except Exception as e_us:
                            logger.error(f"Failed to upsert transaction {transaction_obj.id} to search for user {user_id}: {e_us}")
                        results.append(transaction_obj)
                    else:
                        # Soft delete so the phone's delta sync learns about it.
                        transaction_obj.deleted_at = now
                        transaction_obj.updated_at = now
                        self.db.commit()
                        self.vector_store_service.delete_transaction_from_store(matched_id, str(user_id))
                        try:
                            self.search_index_service.delete_transaction(matched_id, user_id)
                        except Exception as e_us:
                            logger.error(f"Failed to delete transaction {matched_id} from search for user {user_id}: {e_us}")
                        logger.info(f"Transaction {matched_id} soft-deleted for user {user_id}.")
                    continue

                # CREATE
                new_transaction = Transaction(
                    amount=amount,
                    description=description,
                    date=transaction_date,
                    category_id=cat_id,
                    user_id=user_id,
                )
                self.db.add(new_transaction)
                self.db.commit()
                self.db.refresh(new_transaction)
                logger.info(f"Transaction {new_transaction.id} created in DB for user {user_id}.")
                try:
                    self.vector_store_service.add_transaction_to_store(new_transaction, str(user_id))
                except Exception as e_vs:
                    logger.error(f"CRITICAL: Failed to add transaction {new_transaction.id} to vector store for user {user_id} after DB commit: {e_vs}. Data might be inconsistent.")
                try:
                    self.search_index_service.upsert_transaction(new_transaction)
                except Exception as e_us:
                    logger.error(f"Failed to upsert transaction {new_transaction.id} to search for user {user_id}: {e_us}")
                results.append(new_transaction)
            except ValueError as ve:
                logger.error(f"ValueError processing transaction data for user {user_id}. Data: {t_data}. Error: {ve}")
                self.db.rollback()
            except Exception as e_db:
                logger.error(f"Error writing transaction for user {user_id}. Data: {t_data}. Error: {e_db}")
                self.db.rollback()

        return results
