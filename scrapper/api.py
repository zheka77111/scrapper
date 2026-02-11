import asyncio
from datetime import datetime, timedelta, timedelta, timezone
import os
from urllib.parse import urlparse
import os


from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Depends, FastAPI
from sqlalchemy import select
from dateparser import parse
from models import ExtractedData
from pydantic import BaseModel
from providers import config, db_handler
from database_handler import ExtractedDataDB, DatabaseHandler
from fastapi_rss import (
    RSSFeed, RSSResponse, Item, Category, CategoryAttrs,
)

class RSSNews(BaseModel):
    title:str
    url:str
    description:str
    content: str
    category: list[str]

def validate_extracted_to_rss(extracted_data: ExtractedData) -> RSSNews:
    return RSSNews(
        title=extracted_data.title or "",
        url=extracted_data.url,
        description=extracted_data.description or "",
        content=str(extracted_data.content)[:300] or "",
        category = extracted_data.category if extracted_data.category is not None else ["No category"]
    )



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


@app.get('/rss')
async def root(owner: str, 
               limit: int = 50,
               db: AsyncSession = Depends(get_db)):
    if owner != 'aics':
        stmt = select(ExtractedDataDB).where(ExtractedDataDB.owner == owner).order_by(ExtractedDataDB.id.desc()).limit(limit)
        result = await db.execute(stmt)
        db_items = result.scalars().all()
    
        items = [Item(
            title=item.title or "",
            link=item.url,
            description=str(item.content)[:500]+ "..." if item.content else ""

        ) for item in db_items]
        
        feed_data = {
            'title': f'News Feed for {owner.upper()}',
            'link': 'http://localhost:8080/rss',
            'description': 'Latest news feed',
            'last_build_date': datetime.now(),
            'item': items
        }
        
        feed = RSSFeed(**feed_data)
        return RSSResponse(feed)
    else:
        return {'error': 'wrong owner'}


if __name__ == '__main__':
    import uvicorn

    uvicorn.run('api:app', host='127.0.0.1', port=8080, log_level='info')