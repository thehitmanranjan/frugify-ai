# Service for AI extraction and transaction creation
from app.models.transaction import Transaction
from app.models.category import Category
from sqlalchemy.orm import Session as OrmSession
from sqlalchemy import or_
from typing import List
from app.llm.ai_extraction_openai import extract_transactions
from app.services.vector_store_service import VectorStoreService
import logging
import datetime
import re

logger = logging.getLogger(__name__)

MAX_REVIEWED_TRANSACTIONS = 20


class AIExtractionService:
    def __init__(self, db: OrmSession):
        self.db = db
        self.vector_store_service = VectorStoreService(db_session=db)
        from app.services.search_index_service import SearchIndexService
        self.search_index_service = SearchIndexService()

    def get_user_categories(self, user_id: int) -> List[Category]:
        return self.db.query(Category).filter(Category.user_id == user_id).all()

    def get_category_name_by_id(self, category_id: int):
        if not category_id:
            return None
        category = self.db.query(Category).filter(Category.id == category_id).first()
        return category.name if category else None

    def get_category_id_by_name(self, user_id: int, name: str, is_default_fallback: bool = True):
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
        return None

    def _source_category_names(self, user_id: int) -> List[str]:
        """Unique category names for the prompt: the user's own first, then defaults."""
        seen = set()
        names: List[str] = []

        def add(categories):
            for category in categories:
                name = (category.name or "").strip()
                key = name.lower()
                if name and key not in seen:
                    seen.add(key)
                    names.append(name)

        add(self.get_user_categories(user_id))
        add(self.db.query(Category).filter(Category.is_default == True).all())
        return names[:120]

    def _category_is_allowed(self, user_id: int, category_id) -> bool:
        if not category_id:
            return False
        exists = (
            self.db.query(Category)
            .filter(
                Category.id == category_id,
                or_(Category.user_id == user_id, Category.is_default == True),
            )
            .first()
        )
        return exists is not None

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

    def _find_matching_transaction(self, user_id: int, description: str):
        if not description:
            return None
        matched_id = self.vector_store_service.get_most_similar_transaction_id(
            description, str(user_id)
        )
        if not matched_id:
            return None
        return (
            self.db.query(Transaction)
            .filter(
                Transaction.id == int(matched_id),
                Transaction.user_id == user_id,
                Transaction.deleted_at.is_(None),
            )
            .first()
        )

    def _normalize_entry(self, t_data: dict, user_id: int):
        action = str(t_data.get("transaction_type") or "create").strip().lower()
        if action not in {"create", "edit", "delete"}:
            action = "create"

        description = (str(t_data.get("description") or "").strip())[:200] or None

        amount = None
        if action != "delete":
            amount = self._parse_amount(t_data.get("amount"))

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

        category_id = None
        if category_name:
            category_id = self.get_category_id_by_name(
                user_id, category_name, is_default_fallback=False
            ) or self.get_category_id_by_name(
                user_id, category_name, is_default_fallback=True
            )

        item = {
            "transaction_type": action,
            "amount": amount,
            "transaction_date": transaction_date.isoformat() if transaction_date else None,
            "description": description,
            "category_id": category_id,
            "category_name": category_name,
            "matched_transaction_id": None,
            "matched_description": None,
            "valid": True,
            "error": None,
        }

        if action == "create":
            if amount is None:
                item["valid"] = False
                item["error"] = "Missing or invalid amount"
            elif not category_id:
                item["valid"] = False
                item["error"] = f"Unknown category: {category_name or 'none'}"
        else:
            if action == "edit" and amount is None:
                item["valid"] = False
                item["error"] = "Missing or invalid amount"
            elif not description:
                item["valid"] = False
                item["error"] = "No description to match an existing transaction"

            if item["valid"]:
                match = self._find_matching_transaction(user_id, description)
                if match is None:
                    item["valid"] = False
                    item["error"] = "No matching transaction found"
                else:
                    item["matched_transaction_id"] = match.id
                    item["matched_description"] = match.description
                    if action == "edit" and not item["category_id"]:
                        item["category_id"] = match.category_id
                        item["category_name"] = self.get_category_name_by_id(
                            match.category_id
                        )

        return item

    def parse_transactions_from_text(
        self, text: str, user_id: int, source: str = None
    ) -> List[dict]:
        """Extract and normalize transactions without writing anything."""
        category_names = self._source_category_names(user_id)
        if not category_names:
            logger.warning(
                "No categories available for user %s; cannot extract transactions.",
                user_id,
            )
            return []

        extracted = extract_transactions(text, category_names, source=source)
        if not extracted:
            logger.info("No transactions extracted from text for user %s.", user_id)
            return []

        extracted = self._merge_inline_corrections(extracted)

        items = []
        seen_creates = set()
        for t_data in extracted[:MAX_REVIEWED_TRANSACTIONS]:
            if not isinstance(t_data, dict):
                continue
            if t_data.get("is_transaction_message") is False:
                items.append(
                    {
                        "transaction_type": "none",
                        "amount": None,
                        "transaction_date": None,
                        "description": None,
                        "category_id": None,
                        "category_name": None,
                        "matched_transaction_id": None,
                        "matched_description": None,
                        "valid": False,
                        "error": "Not a transaction message",
                    }
                )
                continue

            item = self._normalize_entry(t_data, user_id)
            if item["transaction_type"] == "create" and item["valid"]:
                key = (
                    item["transaction_date"],
                    round(item["amount"], 2),
                    (item["description"] or "").lower(),
                    item["category_id"],
                )
                if key in seen_creates:
                    logger.info(
                        "Skipping duplicate extracted transaction for user %s: %s",
                        user_id,
                        t_data,
                    )
                    continue
                seen_creates.add(key)

            items.append(item)

        return items

    def _apply_item(self, user_id: int, item: dict):
        """Apply one reviewed item. Returns (status_dict, transaction_or_none)."""
        action = str(item.get("transaction_type") or "create").strip().lower()
        if action == "none":
            return {"status": "skipped", "reason": "Not a transaction message"}, None
        if action not in {"create", "edit", "delete"}:
            return {"status": "error", "error": f"Unknown action: {action}"}, None

        client_ref = item.get("client_ref")
        description = (str(item.get("description") or "").strip())[:200] or None

        amount = None
        if action != "delete":
            amount = self._parse_amount(item.get("amount"))

        transaction_date = None
        if item.get("transaction_date") or item.get("date"):
            transaction_date = self._parse_date(
                item.get("transaction_date") or item.get("date")
            )
        if action == "create" and transaction_date is None:
            transaction_date = datetime.date.today()

        category_id = item.get("category_id")
        if not self._category_is_allowed(user_id, category_id):
            category_id = self.get_category_id_by_name(
                user_id, item.get("category_name"), is_default_fallback=True
            )

        now = datetime.datetime.now(datetime.timezone.utc)

        try:
            if action in {"edit", "delete"}:
                transaction_obj = None
                matched_id = item.get("matched_transaction_id")
                if matched_id:
                    transaction_obj = (
                        self.db.query(Transaction)
                        .filter(
                            Transaction.id == int(matched_id),
                            Transaction.user_id == user_id,
                            Transaction.deleted_at.is_(None),
                        )
                        .first()
                    )
                if transaction_obj is None:
                    transaction_obj = self._find_matching_transaction(
                        user_id, description
                    )
                if transaction_obj is None:
                    return {
                        "status": "not_found",
                        "client_ref": client_ref,
                        "error": "No matching transaction found",
                    }, None

                if action == "edit":
                    if amount is None:
                        return {
                            "status": "error",
                            "client_ref": client_ref,
                            "error": "Missing or invalid amount",
                        }, None
                    if not self._category_is_allowed(user_id, category_id):
                        category_id = transaction_obj.category_id

                    transaction_obj.amount = amount
                    if description:
                        transaction_obj.description = description
                    if transaction_date is not None:
                        transaction_obj.date = transaction_date
                    if category_id:
                        transaction_obj.category_id = category_id
                    transaction_obj.updated_at = now
                    self.db.commit()
                    self.db.refresh(transaction_obj)

                    self.vector_store_service.update_transaction_in_store(
                        transaction_obj, str(user_id)
                    )
                    try:
                        self.search_index_service.upsert_transaction(transaction_obj)
                    except Exception as e_us:
                        logger.error(
                            "Failed to upsert transaction %s to search for user %s: %s",
                            transaction_obj.id,
                            user_id,
                            e_us,
                        )
                    return {
                        "status": "updated",
                        "client_ref": client_ref,
                        "transaction_id": transaction_obj.id,
                    }, transaction_obj

                # Soft delete so the phone's delta sync learns about it.
                transaction_obj.deleted_at = now
                transaction_obj.updated_at = now
                self.db.commit()
                self.vector_store_service.delete_transaction_from_store(
                    transaction_obj.id, str(user_id)
                )
                try:
                    self.search_index_service.delete_transaction(
                        transaction_obj.id, user_id
                    )
                except Exception as e_us:
                    logger.error(
                        "Failed to delete transaction %s from search for user %s: %s",
                        transaction_obj.id,
                        user_id,
                        e_us,
                    )
                return {
                    "status": "deleted",
                    "client_ref": client_ref,
                    "transaction_id": transaction_obj.id,
                }, None

            # CREATE
            if amount is None:
                return {
                    "status": "error",
                    "client_ref": client_ref,
                    "error": "Missing or invalid amount",
                }, None
            if not category_id:
                return {
                    "status": "error",
                    "client_ref": client_ref,
                    "error": "Category not found",
                }, None

            new_transaction = Transaction(
                amount=amount,
                description=description,
                date=transaction_date,
                category_id=category_id,
                user_id=user_id,
            )
            self.db.add(new_transaction)
            self.db.commit()
            self.db.refresh(new_transaction)
            logger.info(
                "Transaction %s created in DB for user %s.",
                new_transaction.id,
                user_id,
            )

            try:
                self.vector_store_service.add_transaction_to_store(
                    new_transaction, str(user_id)
                )
            except Exception as e_vs:
                logger.error(
                    "CRITICAL: Failed to add transaction %s to vector store for user %s after DB commit: %s",
                    new_transaction.id,
                    user_id,
                    e_vs,
                )
            try:
                self.search_index_service.upsert_transaction(new_transaction)
            except Exception as e_us:
                logger.error(
                    "Failed to upsert transaction %s to search for user %s: %s",
                    new_transaction.id,
                    user_id,
                    e_us,
                )

            return {
                "status": "created",
                "client_ref": client_ref,
                "transaction_id": new_transaction.id,
            }, new_transaction

        except Exception as error:
            self.db.rollback()
            logger.error(
                "Error applying transaction for user %s. Item: %s. Error: %s",
                user_id,
                item,
                error,
            )
            return {
                "status": "error",
                "client_ref": client_ref,
                "error": str(error),
            }, None

    def apply_reviewed_transactions(self, user_id: int, items: List) -> List[dict]:
        results = []
        for raw in (items or [])[:MAX_REVIEWED_TRANSACTIONS]:
            if isinstance(raw, dict):
                item = raw
            elif hasattr(raw, "model_dump"):
                item = raw.model_dump()
            elif hasattr(raw, "dict"):
                item = raw.dict()
            else:
                continue
            status, _ = self._apply_item(user_id, item)
            results.append(status)
        return results

    def create_transactions_from_text(self, text: str, user_id: int, source: str = None):
        items = self.parse_transactions_from_text(text, user_id, source=source)

        if any(item["transaction_type"] == "none" for item in items):
            return [{"message": "Not a transaction message", "text": text}]

        results = []
        for item in items:
            if not item.get("valid"):
                logger.warning(
                    "Skipping invalid extracted transaction for user %s: %s",
                    user_id,
                    item,
                )
                continue
            _, transaction_obj = self._apply_item(user_id, item)
            if transaction_obj is not None:
                results.append(transaction_obj)
        return results
