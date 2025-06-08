from fastapi import FastAPI
from app.api import ai

app = FastAPI()

app.include_router(ai.router, prefix="/ai", tags=["AI"])

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
