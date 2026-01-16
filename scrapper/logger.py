import sys
from loguru import logger


logger.remove() 
logger.add(sys.stderr)
logger.add("aicrawler.log", level="INFO", rotation= "500 MB")