# SQLAlchemy Category model for frugify-ai
from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, func
from sqlalchemy.orm import relationship
from app.db.base import Base

class Category(Base):
    __tablename__ = "categories"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    type = Column(String, nullable=False)  # "income" or "expense"
    icon = Column(String, nullable=False)
    color = Column(String, nullable=False)
    is_default = Column(Boolean, default=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    user = relationship("User", back_populates="categories")
    transactions = relationship("Transaction", back_populates="category")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
