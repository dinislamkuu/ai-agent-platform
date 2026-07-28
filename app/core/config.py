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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
