import json
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "Layer"
    app_version: str = "0.1.0"
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, v):
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            raw = v.strip()
            if not raw:
                return ["http://localhost:3000", "http://127.0.0.1:3000"]
            if raw.startswith("["):
                return json.loads(raw)
            return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]
        return v

    # Repository & indexing limits (DoS & resource protection)
    max_repo_files: int = 500
    max_file_size_bytes: int = 250_000  # 250 KB per source file
    max_chunk_chars: int = 2500
    max_context_chars: int = 9500  # ~2,400 tokens total context budget per query
    chunk_overlap_lines: int = 3

    # Optional external services (falls back to local in-process store if unset)
    qdrant_url: str | None = None
    qdrant_api_key: str | None = None
    database_url: str | None = None

    # Optional GitHub token for higher rate limits on public repos (backend-only)
    github_token: str | None = None
    github_webhook_secret: str | None = None

    # Session signing secret for tenant isolation
    session_secret: str = "dev-insecure-change-me-in-production"

    # Rate limiting
    rate_limit_requests_per_minute: int = 60

    model_config = {
        "env_prefix": "LAYER_",
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "extra": "ignore",
    }


settings = Settings()
