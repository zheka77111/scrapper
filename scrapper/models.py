from datetime import datetime, timezone
from functools import cached_property
from hashlib import sha256
import os
from typing import Literal, Optional, cast
from dotenv import load_dotenv
from langchain_gigachat import GigaChat
from pydantic import BaseModel, Field
import trafilatura
from dateutil import parser
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    message_to_dict,
)


load_dotenv()
key = os.environ.get('GIGACHAT_API_KEY')
scope = os.environ.get('GIGACHAT_SCOPE')
ssl = os.environ.get('GIGACHAT_VERIFY_SSL_CERTS')

class Date_news(BaseModel):
                "Дата публикации новости в формате UTC datetime.strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'."
                "Если время не задано, верни полночь."
                date: datetime


class Tags(BaseModel):
    """Извлекает тэги из новости исходя из смысла. Тэги из областей технологий"""

    tags: list[str]


class NewsLink(BaseModel):
    """Извлекает ссылки на новости из списка элементов html."""

    news_link: list[str]





class ExtractedData(BaseModel):
    """Универсальная схема извлеченных данных"""
    model_config = {"from_attributes": True}
    url: str = Field(..., description="Исходный URL")
    # url_to_search: HttpUrl = Field(..., description="URL для поиска нужных данных")
    title: str | None = Field(default=None, description="Заголовок/название")
    description: str | None = Field(default=None, description="Описание")
    author: str | None = Field(default=None, description="Автор/контакт")
    published_date: Optional[datetime | str] | None = Field(
        default=None, description="Дата публикации"
    )
    content: str | None = Field(default=None, description="Основной контент")
    summary: str | None = Field(default=None, description="Сумаризация статьи")
    # Meta-информация
    q_metric: int | None = Field(
        default=None,
        description="Количественный показатель цитируемости статьи",
    )
    extracted_at: datetime | str = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    confidence: float = Field(
        default=0.0, ge=0, le=1, description="Уверенность парсера (0-1)"
    )
    extraction_method: Literal["text", "vision", "hybrid"] = Field(
        default="text", description="Метод извлечения"
    )

    tags: Tags | None = Field(
        default=None, description="Список тэгов, собранных с сайта"
    )
    category: list[str] | None = Field(
        default=None, description="Список категорий, к которым отнесена статья"
    )

    extraction_time_ms: float = Field(
        default=0, description="Время извлечения в ms"
    )

    @cached_property
    def hash(self) -> str:
        """Хеш SHA256 от URL для уникальности."""
        return sha256(self.url.encode()).hexdigest()

    @staticmethod
    def get_md_from_html(html) -> str | None:
        """Make md from html"""
        return trafilatura.extract(
            html,
            include_comments=False,
            favor_precision=True,
            include_links=False,
            include_formatting=True,
            with_metadata=True,
        )

    @staticmethod
    async def date_to_utc_format(date: str) -> datetime:
        try:
            dt = parser.parse(date)

        except Exception:
            model_date = GigaChat(credentials=key,
                model='GigaChat-Pro',
                scope='GIGACHAT_API_CORP',
                verify_ssl_certs = False,
                profanity_check=False,
                timeout=300
                ).with_structured_output(schema=Date_news, method='function_calling')
            
            result = await model_date.ainvoke(
                [
                    HumanMessage(f"""Преобразуй дату в формат UTC.
                                                            
                            Вот дата, которую надо преобразовать: {date!r}. 
                            Если дата содержит строку с описанием сколько времени назад была загружена статья,
                            то посчитай время путем вычитания этого времени из datetime.now = {datetime.now()} - {date!r}.
                            """)
                ]
            )
            # print(cast(Date_news,result).date)
            # dt = parser.parse(cast(Date_news,result).date)
            dt = cast(Date_news, result).date
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt

class DocumentMetadata(BaseModel):
    url: str

class Document(BaseModel):
    metadata: DocumentMetadata
    page_content: str | None = None



class FilterRequest(BaseModel):
    direct_url: str
    include_patterns: list[str] = Field(default_factory=list)
    exclude_patterns: list[str] = Field(default_factory=list)
    positive_patterns: list[str] = Field(default_factory=list)
    negative_patterns: list[str] = Field(default_factory=list)
    stop_urls: list[str] = Field(default_factory=list)