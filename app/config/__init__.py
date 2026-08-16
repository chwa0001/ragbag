"""Application configuration loaded from environment variables."""

import logging

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration for the RAG chatbot."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Ollama configuration
    ollama_base_url: str = "http://localhost:11434"
    ollama_llm: str = "gemma4:26b-mlx"
    ollama_embedding_model: str = "qwen3-embedding:8b"

    # ChromaDB configuration
    chroma_persist_directory: str = "chroma_db"

    # Document ingestion
    data_directory: str = "data"
    chunk_size: int = 1000
    chunk_overlap: int = 200

    # Logging configuration
    log_level: str = "INFO"

    # Authentication
    rag_api_key: str = ""

    # Rate limiting
    rate_limit_per_minute: int = 60

    # API configuration
    host: str = "0.0.0.0"
    port: int = 8000

    # CORS — comma-separated list of allowed origins for the frontend dev server
    cors_allow_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origins(self) -> list[str]:
        """Return the configured CORS origins as a list of trimmed strings."""
        return [origin.strip() for origin in self.cors_allow_origins.split(",") if origin.strip()]


# Singleton settings instance
settings: Settings = Settings()


def get_settings() -> Settings:
    """Return the application settings singleton."""
    return settings


logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)
logger.info(
    "Settings loaded: LLM=%s, Embedding=%s, ChromaDB=%s",
    settings.ollama_llm,
    settings.ollama_embedding_model,
    settings.chroma_persist_directory,
)
