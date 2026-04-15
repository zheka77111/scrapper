import asyncio
from datetime import datetime
import os
from urllib.parse import urlparse

limit = int(os.environ.get("LIMIT_SOURCES", 5))


from tenacity import retry, stop_after_attempt, wait_fixed, retry_if_exception_type
# from retry import retry


from firecrawl.v2.utils.error_handler import FirecrawlError
from logger import logger
from providers import config, db_handler
from utils import (
    fetch_data_from_filtered_urls,
    fetch_urls_from_directory_url,
    filter_crawled_job,
    filter_loaded_in_db_urls,
    get_all_ExtractedData_and_save_to_db,
)

@retry(
    stop=stop_after_attempt(5),
    wait=wait_fixed(15),
    retry=retry_if_exception_type(FirecrawlError)
)
async def main(limit:int):
    for source in config["source"]:
        logger.info(f"Обработка источника: {source}")
        try:
            stop_urls = config["source"][source]["config"].get("stop_urls", [])
            exclude_patterns = config["source"][source]["config"].get(
                "excluded", []
            )
            include_patterns = config["source"][source]["config"].get(
                "included", []
            )
            positive_patterns = config["source"][source]["config"].get(
                "positive_patterns", []
            )
            negative_patterns = config["source"][source]["config"].get(
                "negative_patterns", []
            )

            # logger.debug(f"{stop_urls = }")
            # logger.debug(f"{exclude_patterns = }")
            # logger.debug(f"{include_patterns = }")
            # logger.debug(f"{positive_patterns = }")
            # logger.debug(f"{negative_patterns = }")

            links_from_pages = fetch_urls_from_directory_url(source)
            host = urlparse(config["source"][source]['directory_urls'][0]).hostname
            filtered_links_from_pages = filter_crawled_job(
                links_from_pages,
                host=host,
                stop_urls=stop_urls,
                exclude_patterns=exclude_patterns,
                include_patterns=include_patterns,
                positive_patterns=positive_patterns,
                negative_patterns=negative_patterns,
            )

            filtered_links_from_db = await filter_loaded_in_db_urls(
                db_handler, filtered_links_from_pages
            )
            data = fetch_data_from_filtered_urls(filtered_links_from_db[:limit],
                                                 source=source)
            extracted_data = await get_all_ExtractedData_and_save_to_db(
                data, datetime.now(), 
                db_handler,
                owner=config['source'][source].get('owner', 'aics') # Если нет владельца, то значит владелец - aics
            )
            logger.info(
                f"Обработаны следующие документы: {[doc.url for doc in extracted_data]}"
            )
            # raise FirecrawlError("тест retry")
        # except FirecrawlError as e:
        #     logger.error(f"Ошибка скрапинга сайта {source}: {e}")
        #     continue
        except (KeyError, AttributeError) as e:
            logger.error(f"Ошибка в конфигурации источника {source}: {e}")
        except Exception as e:
            logger.error(f"Ошибка скачивания данных с источника {source}: {e}")


if __name__ == "__main__":
    asyncio.run(main(limit))
