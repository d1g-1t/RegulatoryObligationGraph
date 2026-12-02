from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ROG_", env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str = "postgresql+asyncpg://rog:rog@localhost:5432/rog_dev"
    redis_url: str = "redis://localhost:6379/0"
    paseto_secret: str = Field(min_length=32)
    access_ttl_minutes: int = Field(default=30, ge=1)
    refresh_ttl_days: int = Field(default=14, ge=1)
    timezone: str = "Europe/Moscow"
    due_soon_days: int = Field(default=14, ge=1)
    graph_cache_ttl_seconds: int = Field(default=600, ge=1)
    readiness_cache_ttl_seconds: int = Field(default=120, ge=1)
    docs_enabled: bool = True
    log_json: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
