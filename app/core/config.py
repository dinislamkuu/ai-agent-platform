"""Конфигурация приложения из environment variables.

Настройки не читают сеть и не открывают подключения. Это важно для тестов,
CLI-команд и worker: импорт модулей должен быть дешёвым и предсказуемым.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Technical Research Agent"
    app_env: Literal["local", "test", "staging", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    enable_openapi: bool = True
    database_url: str = Field(
        default="postgresql+asyncpg://technical_agent:technical_agent@localhost:5432/technical_agent"
    )
    redis_url: str = Field(default="redis://localhost:6379/0")
    llm_base_url: str = Field(default="https://api.openai.com")
    llm_api_key: str | None = Field(default=None)
    llm_model: str = Field(default="gpt-4o-mini")
    llm_connect_timeout_seconds: float = Field(default=5.0, gt=0)
    llm_read_timeout_seconds: float = Field(default=30.0, gt=0)
    llm_write_timeout_seconds: float = Field(default=10.0, gt=0)
    llm_pool_timeout_seconds: float = Field(default=5.0, gt=0)
    max_structured_output_repairs: int = Field(default=2, ge=0, le=2)
    embedding_model: str = Field(default="text-embedding-3-small")
    embedding_dimensions: int = Field(default=1536, ge=1, le=4096)
    knowledge_dir: str = Field(default="data/knowledge")
    api_key_records: str = Field(default="")
    rate_limit_requests: int = Field(default=60, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
