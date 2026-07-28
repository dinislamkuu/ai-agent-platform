import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_uses_safe_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.app_name == "Technical Research Agent"
    assert settings.app_env == "local"
    assert str(settings.redis_url) == "redis://localhost:6379/0"


def test_settings_rejects_unknown_environment() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="demo")
