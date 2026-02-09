import asyncio
from datetime import datetime, timedelta, timedelta
import os
from urllib.parse import urlparse
import os


from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Depends, FastAPI
from sqlalchemy import select
from dateparser import parse
from models import ExtractedData

from providers import config, db_handler
from database_handler import ExtractedDataDB, DatabaseHandler

# from fastapi_rss import (
#     RSSFeed, RSSResponse, Item, Category, CategoryAttrs,
# )

if os.environ.get('HOMEBREW_CELLAR'):
    DATABASE_URL= "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres"

    db_handler = DatabaseHandler(str(DATABASE_URL))
else:
    db_handler = DatabaseHandler(config['DATABASE_URL'])

# print(config['DATABASE_URL'])
app = FastAPI()




async def get_db():
    async with db_handler.async_session_factory() as db:
        yield db


# async def get_lastday_news()-> list[ExtractedData]:
#     one_day_ago = datetime.now() - timedelta(days=1)
#     stmt = select(ExtractedDataDB).where(ExtractedDataDB.extracted_at > one_day_ago).order_by(ExtractedDataDB.id.desc()).limit(limit)
#     result = await db.execute(stmt)  # await для async
#     return result.scalars().all()

@app.get("/news/last") 
async def get_news(limit: int = 100, db: AsyncSession = Depends(get_db)) -> list[ExtractedData]:  # AsyncSession!
    one_day_ago = datetime.now() - timedelta(days=1)
    stmt = select(ExtractedDataDB).where(ExtractedDataDB.extracted_at > one_day_ago).order_by(ExtractedDataDB.id.desc()).limit(limit)
    result = await db.execute(stmt)  # await для async
    db_items = result.scalars().all()
    
    return [ExtractedData.model_validate(item) for item in db_items]


@app.get("/news/from_date") 
async def get_news_from_date(
    news_from: str, 
    news_to: str, 
    host: str = '',
    limit: int = 100,
    db: AsyncSession = Depends(get_db)
) -> list[ExtractedData]:
    from_date = datetime.strptime(news_from, "%d.%m.%Y")
    to_date = datetime.strptime(news_to, "%d.%m.%Y")

    conditions = [
        ExtractedDataDB.published_date >= from_date,
        ExtractedDataDB.published_date <= to_date
    ]
    
    # Добавляем фильтрацию по хосту если указан
    if host !='':
        conditions.append(ExtractedDataDB.url.like(f'%{host}%'))
    
    stmt = select(ExtractedDataDB).where(*conditions).order_by(
        ExtractedDataDB.published_date.desc()
    ).limit(limit)
    
    result = await db.execute(stmt)
    db_items = result.scalars().all()
    
    return [ExtractedData.model_validate(item) for item in db_items]




# @app.get('/rss')
# async def root():
    
    
#     feed = RSSFeed(**feed_data)
#     return RSSResponse(feed)


# if __name__ == "__main__":
#     uvicorn api:app --host 0.0.0.0 --port 8000
