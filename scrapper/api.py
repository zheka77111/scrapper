import asyncio
from datetime import datetime, timedelta, timedelta, timezone
import os
from urllib.parse import urlparse
import os

from utils import (
    normalize_multiline_list,
    fetch_urls_from_directory_url_demo,
    fetch_data_from_filtered_urls,
    fetch_urls_from_directory_url,
    filter_crawled_job,
    filter_loaded_in_db_urls,
    get_all_ExtractedData_and_save_to_db,
    _filter_host,
    _filter_stop_urls,
    _filter_exclude_patterns,
    _filter_include_patterns,
    _filter_positive_pattern,
    _filter_negative_pattern
)


from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field




from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Depends, FastAPI
from sqlalchemy import select
from dateparser import parse
from models import ExtractedData, Document, FilterRequest
from pydantic import BaseModel
from providers import config, db_handler
from database_handler import ExtractedDataDB, DatabaseHandler
from fastapi_rss import (
    RSSFeed, RSSResponse, Item, Category, CategoryAttrs, GUID
)
import uuid

def generate_guid3(link: str) -> str:
    # Namespace URL (стандартный для RSS) + ссылка на статью
    namespace = uuid.NAMESPACE_URL
    guid = str(uuid.uuid3(namespace, link))
    return guid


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
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="static")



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
async def root(    owner = 'umk',
                    limit: int = 50,
                    days_ago_load: int = 30,
                    days_ago_published: int = 365,
               db: AsyncSession = Depends(get_db)):

    if owner != 'aics':
        period_load = datetime.now() - timedelta(days=days_ago_load)
        period_published = datetime.now() - timedelta(days=days_ago_published)

        stmt = select(ExtractedDataDB).where(ExtractedDataDB.owner == owner, 
                                             ExtractedDataDB.extracted_at > period_load,
                                             ExtractedDataDB.published_date > period_published,
                                             ).order_by(ExtractedDataDB.id.desc()).limit(limit)
        result = await db.execute(stmt)
        db_items = [ExtractedData.model_validate(item) for item in result.scalars().all()]
    
        items = [Item(
            title=item.title or "",
            link=item.url,
            pubDate = item.published_date,
            guid = GUID(content=generate_guid3(link=item.url)),
            description=str(item.content)[:500]+ "..." if item.content else ""

        ) for item in db_items]
        
        feed_data = {
            'title': f'News Feed for {owner.upper()}',
            'link': 'http://your-site.com:8080/rss',
            'description': 'Latest news feed',
            'last_build_date': datetime.now(),
            'language': "ru",
            "feed_url":"https://your-site.com/rss",
            'item': items
        }
        
        feed = RSSFeed(**feed_data)
        return RSSResponse(feed)
    else:
        return {'error': 'wrong owner'}

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={},
    )


@app.post("/api/filter")
async def filter_urls(payload: FilterRequest):
    direct_url = payload.direct_url.strip()
    parsed = urlparse(direct_url)
    host = (parsed.hostname or "").removeprefix("www.")

    include_patterns = normalize_multiline_list(payload.include_patterns)
    exclude_patterns = normalize_multiline_list(payload.exclude_patterns)
    positive_patterns = normalize_multiline_list(payload.positive_patterns)
    negative_patterns = normalize_multiline_list(payload.negative_patterns)
    stop_urls = normalize_multiline_list(payload.stop_urls)

    raw_urls = fetch_urls_from_directory_url_demo(direct_url)

    if raw_urls is None:
        raw_urls = []

    raw_urls = [str(x) for x in raw_urls]

    host_filtered = _filter_host(host, raw_urls)
    stop_filtered = _filter_stop_urls(stop_urls, raw_urls)
    exclude_filtered = _filter_exclude_patterns(exclude_patterns, raw_urls)
    include_filtered = _filter_include_patterns(include_patterns, raw_urls)
    positive_filtered = _filter_positive_pattern(positive_patterns, raw_urls)
    negative_filtered = _filter_negative_pattern(negative_patterns, raw_urls)

    sequential = list(raw_urls)
    sequential = _filter_host(host, sequential)
    sequential = _filter_stop_urls(stop_urls, sequential)
    sequential = _filter_exclude_patterns(exclude_patterns, sequential)
    sequential = _filter_include_patterns(include_patterns, sequential)
    sequential = _filter_positive_pattern(positive_patterns, sequential)
    sequential = _filter_negative_pattern(negative_patterns, sequential)

    return JSONResponse(
        {
            "direct_url": direct_url,
            "host": host,
            "counts": {
                "raw": len(raw_urls),
                "host_filtered": len(host_filtered),
                "stop_filtered": len(stop_filtered),
                "exclude_filtered": len(exclude_filtered),
                "include_filtered": len(include_filtered),
                "positive_filtered": len(positive_filtered),
                "negative_filtered": len(negative_filtered),
                "sequential": len(sequential),
            },
            "results": {
                "raw": raw_urls,
                "host_filtered": host_filtered,
                "stop_filtered": stop_filtered,
                "exclude_filtered": exclude_filtered,
                "include_filtered": include_filtered,
                "positive_filtered": positive_filtered,
                "negative_filtered": negative_filtered,
                "sequential": sequential,
            },
        }
    )

if __name__ == '__main__':
    import uvicorn

    uvicorn.run('api:app', host='127.0.0.1', port=8080, log_level='info')