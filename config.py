import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    
    # Flask Security
    SECRET_KEY = os.getenv("SECRET_KEY")
    
    # MySQL Database Configuration
    MYSQL_USER = os.getenv("MYSQL_USER")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
    MYSQL_HOST = os.getenv("MYSQL_HOST")
    MYSQL_PORT = os.getenv("MYSQL_PORT")
    MYSQL_DB = os.getenv("MYSQL_DB")

    # Full Database URI (Default to MySQL with PyMySQL driver and utf8mb4 for Arabic support)
    SQLALCHEMY_DATABASE_URI = os.getenv( "DATABASE_URL", f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}?charset=utf8mb4"
)
    
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = { "pool_recycle": 280,"pool_pre_ping": True,  }

    # Pagination Defaults
    ITEMS_PER_PAGE = int(os.getenv("ITEMS_PER_PAGE", 10))
    

    # Qdrant Vector Database
    
    
    

    

    
      
    LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG").upper()

    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    OPENAI_MODEL = os.getenv("OPENAI_MODEL")    

    
    
    
    GMAIL_CREDENTIALS_PATH = os.getenv("GMAIL_CREDENTIALS_PATH")
    WEBHOOK_THREAD_POOL_SIZE = int(os.getenv("WEBHOOK_THREAD_POOL_SIZE", "8"))
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    