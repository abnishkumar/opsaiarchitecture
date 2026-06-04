"""Centralised, environment-driven settings.

Everything the application needs to know about its world comes through here.
In a real deployment the values arrive via AWS Secrets Manager -> task env vars;
locally they come from a .env file.
"""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Gemini
    gemini_api_key: str = "dev"
    gemini_embed_model: str = "gemini-embedding-001"
    gemini_llm_model: str = "gemini-flash-lite-latest"

    # Pinecone
    pinecone_api_key: str = "dev"
    pinecone_index: str = "genai-ops-mvp"
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"

    # AWS / deploy
    aws_region_primary: str = "us-east-1"
    aws_region_secondary: str = "us-west-2"

    # Auth
    app_api_key: str = "demo-user-key"
    admin_api_key: str = "demo-admin-key"

    # Runtime knobs
    app_env: str = "local"
    app_max_concurrency: int = 4
    app_rate_limit_per_min: int = 30
    app_cache_ttl_seconds: int = 300
    app_queue_maxsize: int = 100
    app_primary_endpoint: str = "https://generativelanguage.googleapis.com"
    app_secondary_endpoint: str = "https://generativelanguage.googleapis.com"
    app_failover_timeout_seconds: int = 3

    # Testing switch — when True all external calls are stubbed.
    # Tests flip this via monkeypatch; prod always leaves it False.
    offline_mode: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
