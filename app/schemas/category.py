# Pydantic schema for Category
from pydantic import BaseModel

class CategoryOut(BaseModel):
    id: int
    name: str
    type: str
    icon: str
    color: str

    class Config:
        orm_mode = True
