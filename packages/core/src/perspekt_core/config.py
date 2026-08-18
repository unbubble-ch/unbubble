"""Runtime configuration. Every value comes from the environment or ``.env``."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Process-wide settings shared by the API and the pipeline."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="PERSPEKT_",
        extra="ignore",
    )

    environment: Literal["local", "staging", "production"] = "local"
    debug: bool = False

    # --- Storage -----------------------------------------------------------
    database_url: PostgresDsn = Field(
        default=PostgresDsn("postgresql+psycopg://perspekt:perspekt@localhost:5432/perspekt"),
    )
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "articles"

    # --- Inference (litellm in front of Infomaniak, see CLAUDE.md 4.2) -----
    llm_api_base: str = "https://api.infomaniak.com/1/ai"
    llm_api_key: SecretStr | None = None
    llm_fallback_api_base: str | None = None
    llm_fallback_api_key: SecretStr | None = None
    model_synthesis: str = "apertus-70b"
    model_extraction: str = "apertus-8b"
    model_embedding: str = "bge-m3"
    embedding_dim: int = 1024

    # --- Crawling ----------------------------------------------------------
    user_agent: str = "PerspektBot/0.1 (+https://perspekt.ch/bot)"
    crawl_delay_seconds: float = 2.0
    request_timeout_seconds: float = 20.0

    # --- Legal / retention (CLAUDE.md 2.2, open item 4) --------------------
    fulltext_retention_days: int = 30
    teaser_max_chars: int = 200
    quote_max_words: int = 25

    # --- Clustering & story gate ------------------------------------------
    cluster_window_days: int = 7
    cluster_similarity_threshold: float = 0.78
    syndication_similarity_threshold: float = 0.95
    story_gate_min_newsrooms: int = 3

    # --- Observability -----------------------------------------------------
    sentry_dsn: SecretStr | None = None

    # --- API ---------------------------------------------------------------
    api_cors_origins: list[str] = ["http://localhost:3000"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings accessor. Use this rather than instantiating ``Settings``."""
    return Settings()
