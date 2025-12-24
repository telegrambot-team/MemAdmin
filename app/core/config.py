from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

CONFIG_ENV_VAR: Final[str] = "MEMADMIN_CONFIG_PATH"
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH: Final[Path] = PROJECT_ROOT / "config.yaml"


class ConfigError(RuntimeError):
    """Raised when the application configuration cannot be loaded."""


class AppSettings(BaseModel):
    name: str = Field(default="MemAdmin")
    environment: str = Field(default="development")


class LoggingSettings(BaseModel):
    level: str = Field(default="INFO")
    structured: bool = Field(default=True)
    use_utc: bool = Field(default=False)
    timezone: str | None = Field(default=None)
    fmt: str = Field(default="%(asctime)s %(levelname)s %(name)s %(message)s")
    datefmt: str = Field(default="%Y-%m-%dT%H:%M:%S%z")

    def level_value(self) -> int:
        import logging

        level_name = self.level.upper()
        numeric_level = getattr(logging, level_name, None)
        if isinstance(numeric_level, int):
            return numeric_level
        raise ConfigError(f"Unsupported log level: {self.level}")


class DatabaseSettings(BaseModel):
    url: str

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("database url must not be empty")
        return stripped

    def async_url(self) -> str:
        if self.url.startswith("postgresql+"):
            return self.url
        if self.url.startswith("postgresql://") or self.url.startswith("postgres://"):
            return self.url.replace("postgresql://", "postgresql+asyncpg://", 1).replace(
                "postgres://", "postgresql+asyncpg://", 1
            )
        return self.url


class RedisSettings(BaseModel):
    url: str
    fsm_prefix: str = Field(default="fsm")
    cache_prefix: str = Field(default="memadmin")
    deeplink_prefix: str = Field(default="deeplink")

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("redis url must not be empty")
        return stripped


class BotSettings(BaseModel):
    # TODO: change to secretStr
    token: str
    superusers: list[int] = Field(default_factory=list)
    max_media_bytes: int = Field(default=20 * 1024 * 1024)

    @field_validator("token")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("value must not be empty")
        return stripped

    @field_validator("superusers", mode="before")
    @classmethod
    def _parse_superusers(cls, value: object) -> list[int]:
        if value is None:
            return []
        if isinstance(value, str):
            values = [item.strip() for item in value.split(",") if item.strip()]
            return [int(item) for item in values]
        if isinstance(value, list):
            parsed: list[int] = []
            for item in value:
                if isinstance(item, int | str):
                    parsed.append(int(item))
                else:
                    raise TypeError("superusers must contain int or str values")
            return parsed
        raise TypeError("superusers must be a list or a comma-separated string")

    @field_validator("max_media_bytes")
    @classmethod
    def _validate_media_limit(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("max_media_bytes must be positive")
        return value


class Settings(BaseModel):
    app: AppSettings = Field(default_factory=AppSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    database: DatabaseSettings
    redis: RedisSettings
    bot: BotSettings

    @classmethod
    def load(cls, path: Path | str | None = None) -> Settings:
        config_path = resolve_config_path(path)
        raw_config = read_config(config_path)
        try:
            return cls.model_validate(raw_config)
        except ValidationError as exc:  # pragma: no cover - one-shot parsing error surfacing
            raise ConfigError(f"Unable to parse configuration file at {config_path}") from exc


def resolve_config_path(path: Path | str | None) -> Path:
    candidate = _make_path(path)
    if candidate is not None:
        if candidate.is_file():
            return candidate
        raise ConfigError(f"Configuration file not found: {candidate}")

    env_value = os.getenv(CONFIG_ENV_VAR)
    env_path = _make_path(env_value)
    if env_path is not None:
        if env_path.is_file():
            return env_path
        raise ConfigError(f"Configuration file not found: {env_path}")

    if DEFAULT_CONFIG_PATH.is_file():
        return DEFAULT_CONFIG_PATH

    raise ConfigError(
        "Configuration file not found. "
        "Set MEMADMIN_CONFIG_PATH or create config.yaml in the project root."
    )


def read_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as file:
        loaded = yaml.safe_load(file)

    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ConfigError("Configuration file must contain a key-value mapping")

    return loaded


def get_settings(path: Path | str | None = None) -> Settings:
    if path is not None:
        return Settings.load(path)
    return _get_cached_settings()


@lru_cache(maxsize=1)
def _get_cached_settings() -> Settings:
    return Settings.load()


def _make_path(value: Path | str | None) -> Path | None:
    if value is None:
        return None
    if isinstance(value, Path):
        return value.expanduser().resolve()
    stripped = value.strip()
    if not stripped:
        return None
    return Path(stripped).expanduser().resolve()


def reset_settings_cache() -> None:
    _get_cached_settings.cache_clear()
