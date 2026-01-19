import sys
from loguru import logger
import yaml

with open('source_config.yaml', 'r', encoding='utf-8') as f:
    config = yaml.safe_load(f)


logger.remove() 
logger.add(sys.stderr, level=config['logger_level'])
logger.add("aicrawler.log", level="INFO", rotation= "500 MB")