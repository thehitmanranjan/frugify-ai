from pydantic import BaseModel, EmailStr
from typing import Optional

class DeletionRequestForm(BaseModel):
    name: str
    email: EmailStr
    username: Optional[str] = None
    reason: Optional[str] = None
    message: Optional[str] = None
