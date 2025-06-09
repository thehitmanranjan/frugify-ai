from app.db.base import Base
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import relationship

# SQLAlchemy user model


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    full_name = Column(String)
    bio = Column(String)
    avatar = Column(String)

    transactions = relationship("Transaction", back_populates="user")
    categories = relationship("Category", back_populates="user")
