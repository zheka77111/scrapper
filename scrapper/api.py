import asyncio
from datetime import datetime, timedelta, timedelta
import os
from urllib.parse import urlparse
import os


from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Depends, FastAPI
from sqlalchemy import select

from models import ExtractedData

from providers import config, db_handler
from database_handler import ExtractedDataDB, DatabaseHandler



if os.environ.get('HOMEBREW_CELLAR'):
    DATABASE_URL= "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres"

    db_handler = DatabaseHandler(str(DATABASE_URL))
else:
    db_handler = DatabaseHandler(config['DATABASE_URL'])


app = FastAPI()




async def get_db():
    async with db_handler.async_session_factory() as db:
        yield db


@app.get("/news/last") 
async def get_news(limit: int = 100, db: AsyncSession = Depends(get_db)) -> list[ExtractedData]:  # AsyncSession!
    one_day_ago = datetime.now() - timedelta(days=1)
    stmt = select(ExtractedDataDB).where(ExtractedDataDB.extracted_at > one_day_ago).order_by(ExtractedDataDB.id.desc()).limit(limit)
    result = await db.execute(stmt)  # await для async
    return result.scalars().all()



# @app.get("/news/latest", response_model=list[ExtractedData])
# async def get_last_news(limit: int = 100, hours: int = 24,  db: Session = Depends(get_db)):
#     # return db.query(ExtractedDataDB).order_by(ExtractedDataDB.id.desc()).limit(limit).all()
#     time_ago = datetime.now() - timedelta(hours=hours)
#     stmt = select(ExtractedDataDB).where(ExtractedDataDB.extracted_at > one_day_ago).order_by(ExtractedDataDB.id.desc()).limit(limit)
#     result = await db.execute(stmt)
#     return result.scalars().all()

# @app.get("/д", response_model=list[ExtractedData])
# def get_last_news(limit: int = 100, db: Session = Depends(get_db)):
#     return db.query(ExtractedDataDB).order_by(ExtractedDataDB.id.desc()).limit(limit).all()


# @app.get("/facility/all")
# def get_all_facilities(limit: int = 10, db: Session = Depends(get_db)):
#     return db.query(Facility).limit(limit).all()


# @app.get("/booking/all", response_model=List[BookingGet])
# def get_all_bookings(limit: int = 10, db: Session = Depends(get_db)):
#     return db.query(Booking).limit(limit).all()

# if __name__ == "__main__":
#     uvicorn api:app --host 0.0.0.0 --port 8000
