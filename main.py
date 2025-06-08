from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List
from controllers import router as extraction_router

app = FastAPI()

app.include_router(extraction_router)

# In-memory database
items_db = {}

# Pydantic model for request & response validation
class Item(BaseModel):
    id: int
    name: str
    description: str = None
    price: float

# Create item
@app.post("/items/", response_model=Item)
def create_item(item: Item):
    if item.id in items_db:
        raise HTTPException(status_code=400, detail="Item already exists")
    items_db[item.id] = item
    return item

# Read all items
@app.get("/items/", response_model=List[Item])
def read_items():
    return list(items_db.values())

# Read one item
@app.get("/items/{item_id}", response_model=Item)
def read_item(item_id: int):
    item = items_db.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

# Update item
@app.put("/items/{item_id}", response_model=Item)
def update_item(item_id: int, updated_item: Item):
    if item_id != updated_item.id:
        raise HTTPException(status_code=400, detail="ID mismatch")
    if item_id not in items_db:
        raise HTTPException(status_code=404, detail="Item not found")
    items_db[item_id] = updated_item
    return updated_item

# Delete item
@app.delete("/items/{item_id}")
def delete_item(item_id: int):
    if item_id not in items_db:
        raise HTTPException(status_code=404, detail="Item not found")
    del items_db[item_id]
    return {"detail": "Item deleted"}
