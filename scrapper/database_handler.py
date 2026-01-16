import asyncio
import json
from datetime import datetime
from typing import List, Literal, Optional

from models import Tags
from pydantic import BaseModel, Field
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import attributes, declarative_base, sessionmaker
from models import ExtractedData

# ============================================================================
# LOGGING
# ============================================================================

# ============================================================================
# SQL SCRIPT FOR TABLE CREATION
# ============================================================================
#
# CREATE TABLE extracted_data (
#     id SERIAL PRIMARY KEY,
#     url VARCHAR(2048) NOT NULL,
#     title TEXT,
#     description TEXT,
#     author VARCHAR(255),
#     published_date TIMESTAMP WITH TIME ZONE,
#     content TEXT,
#     extracted_at TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP,
#     confidence FLOAT,
#     extraction_method VARCHAR(50),
#     category JSONB,
#     tags JSONB,
#     extraction_time_ms FLOAT,
#     q_metric INT
# );
#
# ============================================================================
# PYDANTIC MODELS
# ============================================================================


# ============================================================================
# SQLALCHEMY SETUP
# ============================================================================

Base = declarative_base()


class ExtractedDataDB(Base):
    """SQLAlchemy ORM model for the extracted_data table."""

    __tablename__ = "extracted_data"

    id = Column(Integer, primary_key=True, autoincrement=True)
    url = Column(String(2048), nullable=False)
    title = Column(Text)
    description = Column(Text)
    author = Column(String(255))
    published_date = Column(DateTime(timezone=True), nullable=True)
    content = Column(Text)
    extracted_at = Column(
        DateTime(timezone=True),  # либо default=func.now()
        nullable=False,
    )
    q_metric = Column(Integer)
    confidence = Column(Float)
    extraction_method = Column(String(50))
    tags = Column(JSON)
    category = Column(JSON)
    extraction_time_ms = Column(Float)


# ============================================================================
# DATABASE INTERACTION CLASS
# ============================================================================


class DatabaseHandler:
    """
    Handles database operations for saving extracted data using asyncpg and SQLAlchemy.
    """

    def __init__(self, database_url: str):
        self.engine = create_async_engine(database_url)
        self.async_session_factory = sessionmaker(
            bind=self.engine, class_=AsyncSession, expire_on_commit=False
        )

    # @event.listens_for(ExtractedDataDB.category, 'set')
    # def normalize_tags_on_set(target, value, oldvalue, initiator):
    #     """Автоматически декодирует при присваивании"""
    #     if isinstance(value, list):
    #         return [tag.encode('utf-8').decode('unicode_escape') for tag in value]
    #     return value

    async def normalize_tags(self, tags: list[str]) -> list[str]:
        """Преобразует escaped Unicode в нормальные строки"""
        return [tag.encode("utf-8").decode("unicode_escape") for tag in tags]

    async def create_tables(self):
        """Creates the necessary tables in the database."""
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def save_extracted_data(self, data: ExtractedData):
        """Saves a single ExtractedData object to the database."""
        async with self.async_session_factory() as session:
            db_object = ExtractedDataDB(
                url=data.url,
                title=data.title,
                description=data.description,
                author=data.author,
                published_date=data.published_date,
                content=data.content,
                extracted_at=data.extracted_at,
                confidence=data.confidence,
                extraction_method=data.extraction_method,
                tags=data.tags.model_dump() if data.tags else None,
                # category=data.category if data.category else None,
                category=json.loads(
                    json.dumps(data.category, ensure_ascii=False)
                ),
                q_metric=data.q_metric,
                extraction_time_ms=data.extraction_time_ms,
            )
            session.add(db_object)
            await session.commit()

    async def save_bulk_extracted_data(self, data_list: List[ExtractedData]):
        """Saves a list of ExtractedData objects to the database in a single transaction."""
        async with self.async_session_factory() as session:
            objects_to_save = []
            for data in data_list:
                db_object = ExtractedDataDB(
                    url=data.url,
                    title=data.title,
                    description=data.description,
                    author=data.author,
                    published_date=data.published_date,
                    content=data.content,
                    extracted_at=data.extracted_at,
                    confidence=data.confidence,
                    extraction_method=data.extraction_method,
                    tags=data.tags.model_dump() if data.tags else None,
                    category=data.category if data.category else None,
                    q_metric=data.q_metric,
                    extraction_time_ms=data.extraction_time_ms,
                )
                objects_to_save.append(db_object)

            session.add_all(objects_to_save)
            await session.commit()

    async def new_save_bulk_extracted_data(
        self, data_list: List[ExtractedData]
    ):
        """Saves bulk data, skipping duplicates."""
        async with self.async_session_factory() as session:
            async with session.begin():
                saved_count = 0
                skipped_count = 0

                for data in data_list:
                    try:
                        db_object = ExtractedDataDB(
                            url=data.url,
                            title=data.title,
                            # price=getattr(data, "price", None),
                            description=data.description,
                            author=data.author,
                            published_date=data.published_date,
                            content=data.content,
                            extracted_at=data.extracted_at,
                            confidence=data.confidence,
                            extraction_method=data.extraction_method,
                            tags=data.tags.model_dump() if data.tags else None,
                            category=data.category if data.category else None,
                            extraction_time_ms=data.extraction_time_ms,
                        )
                        session.add(db_object)
                        await session.flush(
                            [db_object]
                        )  # ← Только текущий объект!
                        saved_count += 1
                    except IntegrityError:
                        skipped_count += 1
                        logging.info(f"Skipped duplicate: {data.url}")
                        # НЕ вызываем rollback() - session.begin() сам управляет транзакцией
                        continue

                logging.info(f"Saved {saved_count}, skipped {skipped_count}")


# ============================================================================
# EXAMPLE USAGE
# ============================================================================


async def main():
    """Demonstrates how to use the DatabaseHandler."""
    # NOTE: Your DATABASE_URL should be configured in your environment,
    # e.g., in a .env file.
    # Example format: "postgresql+asyncpg://user:password@host:port/dbname"
    import os

    from dotenv import load_dotenv

    load_dotenv()
    DATABASE_URL = os.getenv("DATABASE_URL")

    if not DATABASE_URL:
        print("DATABASE_URL environment variable not set. Exiting.")
        return

    print("Initializing database handler...")
    db_handler = DatabaseHandler(DATABASE_URL)

    # print("Creating tables (if they don't exist)...")
    # await db_handler.create_tables()

    print("Preparing sample data...")
    # 1. Create a sample data object with tags
    sample_tags = Tags(tags=["python", "sqlalchemy"])
    single_data_item = ExtractedData(
        url="http://example.com/tech-article",
        title="The Rise of Async Python",
        description="A deep dive into asyncio.",
        author="Jane Doe",
        published_date="2025-12-18",
        content="The full content of the article...",
        tags=sample_tags,
        confidence=0.95,
        extraction_time_ms=150.5,
    )

    # 2. Create a list of data for bulk insertion
    bulk_data_items = [
        ExtractedData(
            url="http://example.com/news/1",
            title="Wireless Headphones",
            author="Vasja",
            description="Noise-cancelling and high-fidelity sound.",
            confidence=0.88,
            extraction_time_ms=95.0,
            published_date=datetime.now().isoformat(),
            content="какая то новость",
            tags=sample_tags,
        ),
        ExtractedData(
            url="http://example.com/news/2",
            title="Wireless Headphones",
            author="Vasja",
            description="Noise-cancelling and high-fidelity sound.",
            confidence=0.88,
            extraction_time_ms=95.0,
            published_date=datetime.now().isoformat(),
            content="какая то новость",
            tags=sample_tags,
        ),
    ]

    print("Saving a single data item...")
    await db_handler.save_extracted_data(single_data_item)
    print("...done.")

    print("Saving a list of data items in bulk...")
    await db_handler.save_bulk_extracted_data(bulk_data_items)
    print("...done.")
    print("Example script finished.")


if __name__ == "__main__":
    asyncio.run(main())
