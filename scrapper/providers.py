from datetime import datetime
import os
from pathlib import Path
import sys
from dotenv import load_dotenv, find_dotenv
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, message_to_dict
from langchain_gigachat import GigaChat 
from pydantic import BaseModel, Field, HttpUrl
from typing import Literal, TypedDict
from PIL import Image
import io
import re
from firecrawl import Firecrawl
import yaml

# parent_dir = Path("/Users/zheka/Documents/ML/Crawler RAG/fire_crawl_repo/firecrawl/first_step.ipynb").parent.parent.parent
# sys.path.insert(0, str(parent_dir))
# sys.path.insert(0, str(Path("/Users/zheka/Documents/ML/Crawler RAG/perp_loader")))
from database_handler import DatabaseHandler
from models import (Tags,
                    Date_news,
                    NewsLink)


# load_dotenv()
# os.environ["USER_AGENT"] = (
#     "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
# )
# key = os.environ.get('GIGACHAT_API_KEY')
# DATABASE_URL = os.getenv("DATABASE_URL")
# if not DATABASE_URL:
#     raise ValueError("DATABASE_URL не установлен!")



# with open('source_config.yaml', 'r', encoding='utf-8') as f:
#     config = yaml.safe_load(f)
load_dotenv()

with open('source_config.yaml', 'r', encoding='utf-8') as f:
    config = yaml.safe_load(f)

key = os.environ.get('GIGACHAT_API_KEY')
DATABASE_URL = config['DATABASE_URL']



db_handler = DatabaseHandler(str(DATABASE_URL))

model = GigaChat(credentials=key,
                model='GigaChat-Pro',
                scope='GIGACHAT_API_CORP',
                verify_ssl_certs = False,
                profanity_check=False,
                timeout=300
                )




text_classificator = GigaChat(credentials=key,
                model='GigaChat-Pro',
                scope='GIGACHAT_API_CORP',
                verify_ssl_certs = False,
                profanity_check=False,
                timeout=300
                ).with_structured_output(Tags,method='function_calling')

links_finder = GigaChat(credentials=key,
                model='GigaChat-2-Max',
                scope='GIGACHAT_API_CORP',
                verify_ssl_certs = False,
                profanity_check=False).with_structured_output(schema=NewsLink,
                                                              method='function_calling')

firecrawl = Firecrawl(api_url=config['firecrawl']['api'],
                      api_key=config['firecrawl']['api-key'])