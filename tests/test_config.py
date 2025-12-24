from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
import yaml

from app.core.config import (
    CONFIG_ENV_VAR,
    ConfigError,
    LoggingSettings,
    Settings,
    get_settings,
    reset_settings_cache,
)
from app.core.logging import configure_logging


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> None:
    reset_settings_cache()
    yield
    reset_settings_cache()


def test_load_settings_from_explicit_path(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "app": {"name": "memadmin-test", "environment": "testing"},
                "logging": {
                    "level": "DEBUG",
                    "structured": True,
                    "use_utc": False,
                    "fmt": "%(levelname)s %(name)s %(message)s",
                    "datefmt": "%H:%M:%S",
                },
                "database": {
                    "url": "postgresql+asyncpg://user:pass@localhost:5432/memadmin-test",
                },
                "redis": {
                    "url": "redis://localhost:6379/0",
                    "fsm_prefix": "test-fsm",
                    "cache_prefix": "test-cache",
                    "deeplink_prefix": "test-deeplink",
                },
                "bot": {
                    "token": "TEST_TOKEN",
                    "superusers": ["12345", "67890"],
                    "max_media_bytes": 1024,
                },
            }
        ),
        encoding="utf-8",
    )

    settings = Settings.load(config_path)

    assert settings.app.name == "memadmin-test"
    assert settings.app.environment == "testing"
    assert settings.logging.level == "DEBUG"
    assert settings.logging.structured is True
    assert settings.database.url.endswith("/memadmin-test")
    assert settings.database.async_url().startswith("postgresql+asyncpg://")
    assert settings.redis.fsm_prefix == "test-fsm"
    assert settings.redis.deeplink_prefix == "test-deeplink"
    assert settings.bot.superusers == [12345, 67890]
    assert settings.bot.max_media_bytes == 1024


def test_get_settings_uses_env_variable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "app": {},
                "logging": {},
                "database": {"url": "postgresql+asyncpg://user:pass@localhost:5432/memadmin"},
                "redis": {"url": "redis://localhost:6379/0"},
                "bot": {"token": "TEST_TOKEN"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv(CONFIG_ENV_VAR, str(config_path))

    settings = get_settings()

    assert settings.app.name == "MemAdmin"
    assert settings.bot.token == "TEST_TOKEN"


def test_level_value_rejects_invalid_levels() -> None:
    logging_settings = LoggingSettings(level="not-a-real-level")
    with pytest.raises(ConfigError):
        _ = logging_settings.level_value()


def test_configure_logging_emits_structured_output(capsys: pytest.CaptureFixture[str]) -> None:
    logging_settings = LoggingSettings(level="INFO", structured=True, use_utc=True)
    configure_logging(logging_settings)

    logger = logging.getLogger("memadmin.test")
    logger.info("structured log test")

    captured = capsys.readouterr().out.strip()
    payload = json.loads(captured)

    assert payload["levelname"] == "INFO"
    assert payload["name"] == "memadmin.test"
    assert payload["message"] == "structured log test"
    assert payload["asctime"].endswith("+0000")


def test_configure_logging_respects_named_timezone(capsys: pytest.CaptureFixture[str]) -> None:
    logging_settings = LoggingSettings(
        level="INFO",
        structured=True,
        use_utc=False,
        timezone="Europe/Moscow",
    )
    configure_logging(logging_settings)

    logger = logging.getLogger("memadmin.tz")
    logger.info("timezone aware log")

    captured = capsys.readouterr().out.strip()
    payload = json.loads(captured)

    assert payload["asctime"].endswith("+0300")


def test_database_settings_require_url(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "app": {},
                "logging": {},
                "database": {"url": "  "},
                "redis": {"url": "redis://localhost:6379/0"},
                "bot": {"token": "TEST_TOKEN"},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError):
        _ = Settings.load(config_path)
