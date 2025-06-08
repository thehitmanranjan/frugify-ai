from fastapi import FastAPI
from app.api.v1.endpoints import user, item

app = FastAPI()

app.include_router(user.router, prefix="/api/v1/users", tags=["Users"])
app.include_router(item.router, prefix="/api/v1/items", tags=["Items"])
