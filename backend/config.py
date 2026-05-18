from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from loguru import logger

ENV_FILE = Path(__file__).parent / ".env"


class Settings(BaseSettings):
    # Database
    database_url: str

    # Redis
    redis_url: str

    # HuggingFace
    hf_api_key: str
    hf_extraction_model: str = "microsoft/Phi-3-mini-128k-instruct"
    hf_summary_model: str = "facebook/bart-large-cnn"
    hf_classification_model: str = "facebook/bart-large-mnli"

    # Embeddings
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384

    # App
    secret_key: str
    environment: str = "development"
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


settings = Settings()
logger.info(f"Config loaded — environment: {settings.environment}")