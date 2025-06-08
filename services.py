from sqlalchemy.future import select
from models import Category

async def get_categories(db):
    result = await db.execute(select(Category.name))
    categories = [row[0] for row in result.all()]
    return categories
