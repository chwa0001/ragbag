"""Application configuration loaded from environment variables."""

import logging

from pydantic_settings import BaseSettings, SettingsConfigDict


def _split(value: str) -> list[str]:
    """Split a comma-separated string into a list of trimmed, non-empty items."""
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    """Configuration for the RAG chatbot."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Ollama configuration
    ollama_base_url: str = "http://localhost:11434"
    ollama_llm: str = "gemma4:26b-mlx"
    ollama_embedding_model: str = "qwen3-embedding:8b"
    # Enable the model's reasoning/thinking mode. When True, Ollama returns the
    # reasoning process separately (surfaced to the client as a `thinking` event).
    # Only models listed under https://ollama.com/search?c=thinking emit it.
    ollama_reasoning: bool = True

    # ChromaDB server configuration
    chroma_host: str = "localhost"
    chroma_port: int = 8000

    # Document ingestion
    data_directory: str = "data"
    chunk_size: int = 1000
    chunk_overlap: int = 200

    # Database (SQLAlchemy async). Default is SQLite for local/dev/test.
    # Docker override (docker-compose.yml): postgresql+asyncpg://...
    database_url: str = "sqlite+aiosqlite:///./data/agent.db"

    # calculate tool (numexpr, sandboxed arithmetic evaluation)
    # Enable/disable the `calculate` tool without a code change. When False, the
    # tool is omitted from the agent's tool list.
    calculate_enabled: bool = True
    # Maximum length (in characters) of an expression `calculate` will evaluate.
    calc_max_length: int = 4096

    # search_web tool (local Firecrawl server, web search + scrape -> KB ingestion)
    # Base URL of the local Firecrawl server. Local dev (uvicorn on host) uses
    # localhost; docker-compose.yml overrides this to host.docker.internal.
    firecrawl_base_url: str = "http://localhost:3002"
    # Enable/disable the `search_web` tool without a code change. When false, the
    # tool is omitted from the agent's tool list.
    firecrawl_enabled: bool = True
    # Number of search hits to fetch (top-k) from Firecrawl.
    firecrawl_search_limit: int = 5
    # Maximum allowed firecrawl_search_limit (hard cap).
    firecrawl_max_limit: int = 10
    # Maximum length (in characters) of a search query / scrape URL.
    firecrawl_max_query_length: int = 1024
    # HTTP timeout (seconds) for a single Firecrawl request.
    firecrawl_timeout_seconds: int = 30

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

    # Guardrails (Guardrails-AI rule-based validators, no model download required)
    guardrails_enabled: bool = True
    # Comma-separated scanner names. No-model blocking scanners:
    # input: BanSubstrings, TokenLimit, InvisibleText, Regex
    # output: BanSubstrings, Regex
    # Add "PII" / "DetectPII" to enable Presidio PII masking (mask, not block).
    guardrail_input_scanners: str = "BanSubstrings,TokenLimit,InvisibleText,Regex,PII"
    guardrail_output_scanners: str = "BanSubstrings,Regex"
    guardrail_input_banned_substrings: str = ""
    guardrail_input_blocked_patterns: str = ""
    guardrail_output_banned_substrings: str = "secret,password"
    guardrail_output_blocked_patterns: str = ""
    guardrail_input_max_tokens: int = 8192
    guardrail_blocked_message: str = (
        "I'm sorry, I can't help with that. Please rephrase your request."
    )
    # PII masking (Presidio). Comma-separated PII entity types; empty falls back
    # to the default set in guardrail_service.
    guardrail_pii_entities: str = ""
    guardrail_pii_language: str = "en"
    guardrail_pii_score_threshold: float = 0.5

    @property
    def input_banned_substrings(self) -> list[str]:
        return _split(self.guardrail_input_banned_substrings)

    @property
    def input_blocked_patterns(self) -> list[str]:
        return _split(self.guardrail_input_blocked_patterns)

    @property
    def output_banned_substrings(self) -> list[str]:
        return _split(self.guardrail_output_banned_substrings)

    @property
    def output_blocked_patterns(self) -> list[str]:
        return _split(self.guardrail_output_blocked_patterns)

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
    f"{settings.chroma_host}:{settings.chroma_port}",
)
