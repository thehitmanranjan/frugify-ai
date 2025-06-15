# Service for AI extraction and transaction creation
from app.models.transaction import Transaction
from app.models.category import Category
from app.db.session import SessionLocal
from sqlalchemy.orm import Session as OrmSession
from app.schemas.transaction import TransactionCreate
from typing import List
from app.llm.ai_extraction_openai import extract_transactions
class AIExtractionService:
    def __init__(self, db: OrmSession):
        self.db = db

    def get_user_categories(self, user_id: int) -> List[Category]:
        return self.db.query(Category).filter(Category.user_id == user_id).all()

    def get_category_id_by_name(self, user_id: int, name: str) -> int:
        cat = self.db.query(Category).filter(Category.user_id == user_id, Category.name == name).first()
        if cat:
            return cat.id
        # fallback to default category
        cat = self.db.query(Category).filter(Category.is_default == True, Category.name == name).first()
        if cat:
            return cat.id
        return None

    def create_transactions_from_text(self, text: str, user_id: int) -> List[Transaction]:
        categories = self.get_user_categories(user_id)
        category_names = [c.name for c in categories]
        extracted = extract_transactions(text, category_names)
        created = []
        if not extracted:
            return []
        for t in extracted:
            cat_id = self.get_category_id_by_name(user_id, t['category'])
            if not cat_id:
                continue
            tx = Transaction(
                amount=t['amount'],
                description=t.get('description'),
                date=t.get('transaction_date'),
                category_id=cat_id,
                user_id=user_id
            )
            self.db.add(tx)
            created.append(tx)
        self.db.commit()
        return created
