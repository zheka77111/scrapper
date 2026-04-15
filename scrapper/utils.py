import copy
import json
import re
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import cast
from urllib.parse import urlparse

import dateutil
from database_handler import DatabaseHandler, ExtractedDataDB
from firecrawl.types import (
    BatchScrapeJob,
    CrawlJob,
    Document,
    DocumentMetadata,
)
from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
)
from models import ExtractedData, NewsLink, Tags
from logger import logger
from providers import (
    config,
    firecrawl,
    links_finder,
    
    model,
    text_classificator,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from trafilatura import html2txt




class UniversalExtractor:
    """
    AI-powered extraction без CSS селекторов:
    - Text-first: быстро на базе HTML
    - Vision fallback: точно на базе скриншота
    - Hybrid: оба метода с fallback
    """

    def __init__(self, model, tag_responder, links_finder):
        self.client = model

        self.tag_responder = tag_responder

        self.links_finder = links_finder

    async def get_tags(self, data: ExtractedData) -> Tags:
        system_prompt = """Ты специалист по оценке новостей. Твоя задача
            прочитать новость и определить тематику новости, присвой теги из списка тэгов.
            
        """
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(
                content=f"""Вот текст новости: 
                                 {data.model_dump_json(indent=2, include=["title", "description", "content"])}"""
            ),
        ]
        response = await self.tag_responder.ainvoke(input=messages)

        return response

    async def get_artiles(self, html: str) -> NewsLink:
        system_prompt = """Ты специалист по парсингу сайтов. Твоя задача 
        понять, где на странице находится список новостей и получить 
        все ссылки на новости. Другие ссылки, которые не входят список новостей не включай в ответ.
        Верни ссылки в виде: https://habr.com/ru/articles/976188/ 
            
        """
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=f"""Вот html страницы: {html}"""),
        ]
        response = await self.links_finder.ainvoke(input=messages)
        logger.info(response)
        response = [link.split(",") for link in response]
        return response

    async def extract_text_with_llm(
        self, html: str, url: str
    ) -> tuple[ExtractedData, float] | tuple[None, float]:
        """
        Первый проход: быстрое извлечение на базе HTML
        Возвращает (data, confidence)
        """

        system_prompt = """Ты универсальный веб-парсер. 
        Твоя задача извлекать информацию из HTML без использования CSS селекторов.
        Анализируй смысл контента, а не структуру.
        Возвращай ТОЛЬКО валидный JSON без дополнительного текста.

        Извлеки следующие поля:
        - author:str (автор/контакт/user в начале статьи если есть).
        - q_metric:int (количество лайков/репостов/комментариев/просмотров/читателей если есть)
        Если данных нет - поле может быть null.
        """

        # - title:str (заголовок/название)
        # - description:str (описание/контент)
        # - author:str (автор/контакт если есть).
        # - published_date:str (дата если есть)
        # - q_metric:int (количество лайков/репостов/комментариев если есть)

        user_prompt = f"""Из этого HTML контента извлеки информацию.
                HTML:
                {html}
                ПРАВИЛА ИЗВЛЕЧЕНИЯ:
                Верни ТОЛЬКО JSON:
                {{
                    "author": "...",
                    "q_metric": "..."
                }}
                """
        # "title": "...",
        # "description": "...",
        # "author": "...",
        # "published_date": "..."
        # "q_metric": "..."

        try:
            logger.info("🤖 Text-first extraction starting...")

            # response = await self.client.messages.create(
            #     model="GigaChat-2-MAX",
            #     max_tokens=5000,
            #     temperature=0,
            #     system=system_prompt,
            #     messages=[{"role": "user", "content": user_prompt}]
            # )
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt),
            ]
            response = await self.client.ainvoke(input=messages)

            # Парсим JSON

            response_text = response.content

            # Очищаем от markdown
            response_text = response_text.strip()
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]

            data_dict = json.loads(response_text.strip())
            data_dict["url"] = url
            data_model = ExtractedData.model_validate(data_dict)

            # Вычисляем уверенность
            filled_fields = sum(1 for v in data_dict.values() if v)
            confidence = min(0.9, 0.5 + (filled_fields / 6 * 0.4))

            logger.info(
                f"✅ Text extraction: {confidence:.1%} confidence, {filled_fields} fields"
            )

            return data_model, float(f"{confidence:.2f}")

        except json.JSONDecodeError as e:
            logger.warning(f"⚠️  JSON parse error in text extraction: {e}")
            return None, 0.0
        except Exception as e:
            logger.error(f"❌ Text extraction error: {e}")
            return None, 0.0


class NotExtractTrafilturaError(ValueError):
    def __init__(self, message):
        self.message = message
        super().__init__(self.message)


# raise NotExtractError("Ошибка парсинга даты")
class NoneExtractTrafilturaError(ValueError):
    def __init__(self, message):
        self.message = message
        super().__init__(self.message)


# raise NotExtractError("Ошибка парсинга даты")


def get_flat_list(array: list[list]):
    flat_list = []
    for list in array:
        flat_list.extend(list)
    return flat_list


def fetch_urls_from_directory_url(source: str) -> list[str]:
 
    result = []
    urls = config["source"][source]["directory_urls"]
    headers = config['source'][source]['config'].get("headers", {})
    kwargs = config['source'][source]['config'].get("scraper_config", {})
    kwargs['formats'] = ['links']
    kwargs['headers'] = headers
    logger.debug(f"параметры: {kwargs}")
    # logger.debug(f"{urls = }")
    if not isinstance(urls, list):
        urls = [urls]
    for url in urls:
        
        result.append(
            firecrawl.scrape(
                url=url,
                **kwargs,
            )
        )
    return get_flat_list([job.links for job in result])

def fetch_urls_from_directory_url_demo(source: str) -> list[str]:
 
    result = []
    urls = source
    headers = config['source']['huggingface']['config'].get("headers", {})
    kwargs = config['source']['huggingface']['config'].get("scraper_config", {})
    kwargs['formats'] = ['links']
    kwargs['headers'] = headers
    logger.debug(f"параметры: {kwargs}")
    # logger.debug(f"{urls = }")
    if not isinstance(urls, list):
        urls = [urls]
    for url in urls:
        
        result.append(
            firecrawl.scrape(
                url=url,
                **kwargs,
            )
        )
    return get_flat_list([job.links for job in result])


async def filter_loaded_in_db_urls(
    db_handler: DatabaseHandler, urls: list[str]
) -> list[str]:
    """Возвращает только новые URL, которых нет в БД"""
    if not urls:
        return []

    # Получаем все существующие URL из базы
    existing_stmt = select(ExtractedDataDB.url).where(
        ExtractedDataDB.url.in_(urls)
    )
    async with db_handler.async_session_factory() as session:
        result = await session.execute(existing_stmt)
        existing_rows = result.fetchall()
        existing_urls = {row[0] for row in existing_rows}

    # Фильтруем новые
    # new_urls = [url for url in urls if url not in existing_urls]
    new_urls = list(filter(lambda x: x not in existing_urls, urls))
    logger.debug(f"поступило в фильтр загруженных документов: {len(urls)}")
    logger.debug(
        f"Отфильтровано загруженных документов: {len(urls) - len(new_urls)}"
    )
    logger.info(f"Найдено новых документов: {len(new_urls)}")
    return list(set(new_urls))


def fetch_data_from_filtered_urls(urls: list[str],
                                  source: str) -> list[Document]:
    SOURCES = list(config["source"].keys())
    # print(SOURCES)
    if source not in SOURCES:
        logger.error(
            f"Источник {source} отсутствует в списке источников на парсинг."
        )
        raise ValueError(f"Источник {source} отсутствует в списке источников на парсинг.")
    result = []
    if not isinstance(urls, list):
        raise ValueError(f"Источник {source} не правильный список ссылок {urls}")
    for url in urls:
        headers = config['source'][source]['config'].get("headers", {})
        kwargs = config['source'][source]['config'].get("scraper_config", {})
        kwargs['formats'] = ['html']
        kwargs['headers'] = headers
        logger.debug(f"параметры: {kwargs}")
        
        temp = firecrawl.scrape(
                url=url,
                **kwargs
            )
        logger.debug(f"temp {temp}")
        result.append(temp)
    return result


#  хабр -----------------------
def get_habr_pages(page: int = 1):
    hubs = config["source"]["habr.ru"]["config"]["hubs"]
    categories = config["source"]["habr.ru"]["config"]["categories"]
    links = []
    for hub in hubs:
        for cat in categories:
            if page == 0 or page == 1:
                links.append(
                    f"{config['source']['habr.ru']['directory_url']}/hubs/{hub}/{cat}"
                )
            else:
                links.append(
                    f"{config['source']['habr.ru']['directory_url']}/hubs/{hub}/{cat}"
                )
                links.extend(
                    [
                        f"{config['source']['habr.ru']['directory_urls']}/hubs/{hub}/{cat}/page{p}"
                        for p in range(1, page + 1)
                    ]
                )
    tags = ["ai", "ии", "нейросеть", "искусственный интеллект", "llm", "rag"]
    links.extend(
        [
            f"https://habr.com/ru/search/?q=[{tag}]&target_type=posts&order=relevance"
            for tag in tags
        ]
    )

    return links


def get_habr_dirty_article_links(urls: list[str]) -> BatchScrapeJob:
    results = firecrawl.batch_scrape(
        urls=get_habr_pages(1),
        # { 'type': "json",  "schema": habr_links_schema }
        formats=["links"],
        only_main_content=True,
        # actions
        store_in_cache=False,
    )
    return results


#  -----------------------


async def extract_text(html: str):
    model_extract_data = model.with_structured_output(
        ExtractedData, method="function_calling"
    )
    response = await model_extract_data.ainvoke(
        [
            SystemMessage(""" Ты универсальный веб-парсер. 
Твоя задача извлекать информацию из HTML без использования CSS селекторов.
Анализируй смысл контента, а не структуру.
Возвращай ТОЛЬКО валидный JSON без дополнительного текста."""),
            HumanMessage(
                f"""Вот  html, из которого надо извлечь данные: {html}"""
            ),
        ]
    )
    return response


def parse_date(content_with_metadata: str):
    pat = re.compile(r"date:\s*(\d{4}-\d{2}-\d{2})")
    result = re.search(pat, content_with_metadata)
    date = (
        result.group(1)
        if result is not None
        else datetime.now(timezone.utc).isoformat()
    )
    return dateutil.parser.parse(date, tzinfos={"UTC": timezone.utc})


def get_msk_crawl_job(expires_at: datetime):
    plus3_tz = timezone(timedelta(hours=3))
    if expires_at.tzinfo is None:
        expires_utc = expires_at.replace(tzinfo=timezone.utc)
    else:
        expires_utc = expires_at.astimezone(timezone.utc)
    downloaded_utc = expires_utc - timedelta(days=1)
    return downloaded_utc.astimezone(plus3_tz)


def dedup_crawled_links(docs: list[str]) -> list[str]:
    res = list(set(docs))
    logger.debug(f"Links after deduplication: {len(res)}")
    return res


def dedup_crawled_docs(docs: CrawlJob | list[Document]) -> list[Document]:
    "Deduplicate links in list of crawled docs"
    if isinstance(docs, CrawlJob):
        _docs = copy.deepcopy(docs.data)
    if isinstance(docs, list):
        _docs = copy.deepcopy(docs)
    else:
        raise TypeError("docs должен быть CrawlJob или list[Document]")

    seen = set()
    unique: list[Document] = []
    for doc in _docs:
        _hash = sha256(str(doc.metadata.url).encode()).hexdigest()
        if _hash in seen:
            continue
        else:
            seen.add(_hash)
            unique.append(doc)

    return unique


def clean_html(html: str) -> str:
    """Очистка HTML для отправки Claude (экономим токены)"""
    # Удаляем скрипты и стили
    html = re.sub(
        r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE
    )
    html = re.sub(
        r"<style[^>]*>.*?</style>", "", html, flags=re.DOTALL | re.IGNORECASE
    )

    # Удаляем комментарии
    html = re.sub(r"<!--.*?-->", "", html, flags=re.DOTALL)

    # Удаляем data-* атрибуты (трекинг)
    html = re.sub(r'\sdata-[a-zA-Z0-9_-]+="[^"]*"', "", html)

    # Нормализуем whitespace
    html = re.sub(r"\s+", " ", html).strip()

    return html  # Максимум 15k символов


# @overload
# def _filter_host(host: str, res: list[Document]) -> list[Document]: ...
# @overload
# def _filter_host(host: str, res: list[str]) -> list[str]: ...


def _filter_host(host: str, res: list[Document] | list[str]) -> list:
    return [
    x for x in res
    if (urlparse(str(x)).hostname or "").removeprefix("www.") == host.removeprefix("www.")
]


def _filter_stop_urls(stop_urls, res: list[Document] | list[str]):
    # if stop_urls == []:
    #     return res
    return list(
        filter(
            lambda x: (
                x
                if str(cast(DocumentMetadata, x.metadata).url) not in stop_urls
                else None
            )
            if isinstance(x, Document)
            else (x if str(x) not in stop_urls else None),
            res,
        )
    )


def _filter_exclude_patterns(
    exclude_patterns: list[str], res: list[Document] | list[str]
):
    # if exclude_patterns == []:
    #     return res
    # for exclude_pattern in exclude_patterns:
    return list(
        filter(
            lambda x: (
                x
                if all(
                    pattern not in str(cast(DocumentMetadata, x.metadata).url)
                    for pattern in exclude_patterns
                )  # any(x in '#asdf' for x in ["#","1"])
                else None,
                res,
            )
            if isinstance(x, Document)
            else (
                x
                if all(pattern not in x for pattern in exclude_patterns)
                else None
            ),
            res,
        )
    )


def _filter_include_patterns(
    include_patterns: list[str], res: list[Document] | list[str]
):
    # if include_patterns == []:
    #     return res
    # for include_pattern in include_patterns:
    return list(
        filter(
            lambda x: (
                x
                if any(
                    p in str(cast(DocumentMetadata, x.metadata).url)
                    for p in include_patterns
                )
                else None,
                res,
            )
            if isinstance(x, Document)
            else (
                x
                if any(pattern in x for pattern in include_patterns)
                else None
            ),
            res,
        )
    )


def _filter_positive_pattern(
    patterns: list[str], res: list[Document] | list[str]
):
    # if patterns == []:
    #     return res
    # for pattern in patterns:
    compiled_patterns = [re.compile(pattern) for pattern in patterns]
    return list(
        filter(
            lambda x: (
                x
                if all(
                    re.match(p, str(cast(DocumentMetadata, x.metadata).url))
                    for p in compiled_patterns
                )
                else None,
                res,
            )
            if isinstance(x, Document)
            else (
                x if all(re.match(p, x) for p in compiled_patterns) else None
            ),
            res,
        )
    )


def _filter_negative_pattern(
    patterns: list[str], res: list[Document] | list[str]
):
    compiled_patterns = [re.compile(pattern) for pattern in patterns]
    return list(
        filter(
            lambda x: (
                x
                if all(
                    not re.match(
                        p, str(cast(DocumentMetadata, x.metadata).url)
                    )
                    for p in compiled_patterns
                )
                else None,
                res,
            )
            if isinstance(x, Document)
            else (
                x
                if all(not re.match(p, x) for p in compiled_patterns)
                else None
            ),
            res,
        )
    )

def normalize_multiline_list(items: list[str]) -> list[str]:
    result: list[str] = []
    for item in items:
        for part in item.splitlines():
            part = part.strip()
            if part:
                result.append(part)
    return result


def filter_crawled_job(
    jobs: list[Document] | list[str],
    host: str,
    stop_urls: list[str] = [],
    include_patterns: list[str] = [],
    exclude_patterns: list[str] = [],
    positive_patterns: list[str] = [],
    negative_patterns: list[str] = [],
):
    "Filter all excluded links from config"
    logger.debug(f"Links before filtering: {len(jobs)!r}")
    res = _filter_host(host, jobs)
    logger.debug(f"Links after _filter_host: {len(res)!r}") 
    res = _filter_stop_urls(stop_urls, res) if stop_urls != [] and stop_urls is not None else res
    logger.debug(
        f"Links after stop_urls: {len(res)!r}"
    ) if stop_urls != [] else None
    res = (
        _filter_include_patterns(include_patterns, res)
        if include_patterns != [] and include_patterns is not None
        else res
    )
    logger.debug(
        f"Links after  include path: {len(res)!r}"
    ) if include_patterns != [] else None
    res = (
        _filter_exclude_patterns(exclude_patterns, res)
        if exclude_patterns != [] and exclude_patterns is not None
        else res
    )
    logger.debug(
        f"Links after exclude path: {len(res)!r}"
    ) if exclude_patterns != [] else None

    res = (
        _filter_positive_pattern(positive_patterns, res)
        if positive_patterns != [] and positive_patterns is not None
        else res
    )
    logger.debug(
        f"Links after positive pattern: {len(res)!r}"
    ) if positive_patterns != [] else None

    res = (
        _filter_negative_pattern(negative_patterns, res)
        if negative_patterns != [] and negative_patterns is not None
        else res
    )
    logger.debug(
        f"Links after negative pattern: {len(res)!r}"
    ) if negative_patterns != [] else None

    try:
        is_link = True if isinstance(res[0], str) else False
    except IndexError:
        logger.debug("Результат фильтрации - пустой массив")
        return []
    return dedup_crawled_docs(res) if not is_link else dedup_crawled_links(res)


async def get_article_summary(content: str) -> str:
    result = await model.ainvoke(
        [
            HumanMessage(f"""Суммаризируй статью по следующим правилам. 
                                                ЭТАП 1: ЭКСТРАКЦИЯ
1. Внимательно прочитай весь текст статьи
2. Выдели 5-7 ключевых предложений или фрагментов, содержащих:
- Основные аргументы и выводы
- Важные данные и статистику
- Центральные утверждения
3. Выпиши эти фрагменты дословно, сохраняя их точность
ЭТАП 2: АБСТРАКТИВНЫЙ СИНТЕЗ
1. Проанализируй выделенные фрагменты и определи основную тему и идею
2. Переформулируй содержание своими словами, создав связный текст
3. Убедись, что ты:
- Сохранил все ключевые факты и аргументы
- Логически структурировал информацию
- Избежал повторений и избыточности
- Уместил саммари в 150-200 слов.
Верни только результат 2 Этапа.
    ТЕКСТ СТАТЬИ: {content!r}""")
        ]
    )
    return result.content


async def get_tags(data: ExtractedData) -> list[str]:
    system_prompt = """Ты специалист по оценке новостей. Твоя задача
            прочитать новость и определить тематику новости, присвой теги из списка тэгов.
            
        """
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(
            content=f"""Вот текст новости: 
                                 {data.model_dump_json(indent=2, include=["title", "description", "content"])}"""
        ),
    ]
    response = await text_classificator.ainvoke(input=messages)

    return cast(Tags, response).tags


async def extract_data_without_llm(
    doc: Document, content: str
) -> ExtractedData | None:
    if doc is not None:
        if isinstance(doc.metadata, DocumentMetadata):
            data = ExtractedData(
                url=str(cast(DocumentMetadata, doc.metadata).url)
            )
            data.title = cast(DocumentMetadata, doc.metadata).title
            data.description = cast(DocumentMetadata, doc.metadata).description
            data.published_date = parse_date(content)
        else:
            raise ValueError("Объект документа не содержит url")
        data.content = content
        data.extracted_at = datetime.now(timezone.utc)
        return data
    else:
        return None


async def extract_data(doc: Document, extracted_time: datetime):
    extractor = UniversalExtractor(model, text_classificator, links_finder)
    try:
        # print(doc)
        html2txt_content = html2txt(doc.html, clean=False)
        # print(html2txt_content)
        content = ExtractedData.get_md_from_html(doc.html)
        # print(content)
        all_content = "\n".join([html2txt_content, str(content)])
    except:
        raise NotExtractTrafilturaError(
            f"Ошибка в парсинге html страницы {doc.metadata.url}."
        )

    try:
        data, confidence = await extractor.extract_text_with_llm(
            all_content, str(doc.metadata.url)
        )
        logger.debug(f"{data = }")
    except:
        return extract_data_without_llm(doc, str(content))

        # raise NoneExtractTrafilturaError("Результат парсинга html - пустая строка! {doc.metadata.url}")

    if data is None:
        raise ValueError(
            f"Ошибка экстаркции текстовых данных: {doc.metadata.url}"
        )
    data.confidence = confidence
    data.content = ExtractedData.get_md_from_html(doc.html)
    if isinstance(data.published_date, str):
        data.published_date = (
            await ExtractedData.date_to_utc_format(data.published_date)
            if data.published_date is not None
            else datetime.now()
        )
    data.summary = await get_article_summary(str(data.content))
    data.extracted_at = datetime.now(tz=timezone.utc)
    # (get_msk_crawl_job(extracted_time)
    #                     if isinstance(extracted_time, datetime)
    #                     else datetime.now())

    data.category = await get_tags(data)

    return data


async def fast_extract_data(doc: Document, llm_parse:bool = False):
    extractor = UniversalExtractor(model, text_classificator, links_finder)
    try:
        # print(doc)
        html2txt_content = clean_html(html2txt(doc.html, clean=False))
        # print(html2txt_content)
        content = ExtractedData.get_md_from_html(doc.html)
        # print(content)
        # all_content = "\n".join([html2txt_content, str(content)])
        if llm_parse:
            data, confidence = await extractor.extract_text_with_llm(
            html2txt_content, str(doc.metadata.url)
        )
        else:
            data = await extract_data_without_llm(doc, str(content))
        data = ExtractedData(url=str(cast(DocumentMetadata, doc.metadata).url))
        data.title = cast(DocumentMetadata, doc.metadata).title
        data.description = cast(DocumentMetadata, doc.metadata).description
        data.published_date = (
            parse_date(content)
            if content is not None
            else datetime.now(timezone.utc)
        )

        logger.debug(f"{data = }")
    except:
          

        raise ValueError("Результат парсинга html - пустая строка! {doc.metadata.url}")

    if data is None:
        raise ValueError(
            f"Ошибка экстаркции текстовых данных: {doc.metadata.url}"
        )
    data.confidence = 0.8 if not llm_parse else confidence
    # удаляю метаданные из контента
    data.content = (
        content[str(content).find("---\n", 10) + 4 :] if content else None
    )
    if isinstance(data.published_date, str):
        data.published_date = (
            await ExtractedData.date_to_utc_format(data.published_date)
            if data.published_date is not None
            else datetime.now()
        )
    data.summary = await get_article_summary(str(data.content))
    data.extracted_at = datetime.now(tz=timezone.utc)
    # (get_msk_crawl_job(extracted_time)
    #                     if isinstance(extracted_time, datetime)
    #                     else datetime.now())

    data.category = [i.encode().decode() for i in (await get_tags(data))]
    return data


async def flush_to_DB(
    extracted_data_list: list[ExtractedData], db_handler: DatabaseHandler
) -> None:
    for data in extracted_data_list:
        try:
            await db_handler.save_bulk_extracted_data(data)
            logger.info(f"Документ {data.url!r} загружен в базу данных.")
        except IntegrityError:
            logger.info(f"Документ {data.url!r} не загружен в базу данных.")
            continue


async def get_all_ExtractedData_and_save_to_db(
    filtered_job: list[Document],
    expires_at: datetime,
    db_handler: DatabaseHandler,
    owner: str
):
    extracted_data_list: list[ExtractedData] = []
    non_extracted_data_list: list[Document] = []
    for doc in filtered_job:
        try:
            extracted_doc = await fast_extract_data(doc)
            extracted_data_list.append(cast(ExtractedData, extracted_doc))
        except Exception as e:
            non_extracted_data_list.append(doc)
            logger.error(f"Ошибка извлечения данных: {e}")
        try:
            if extracted_doc.content is not None:
                await db_handler.save_extracted_data(extracted_doc, owner) 
            logger.info(f"{extracted_doc.url} загружен в базу данных.")
        except Exception as e:
            logger.error(f"Ошибка записи в базу данных: {e}")
    logger.debug(f"Не загружены: {non_extracted_data_list =}")
    return extracted_data_list
