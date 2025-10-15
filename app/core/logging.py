from __future__ import annotations

import logging
import sys
from datetime import UTC, datetime, tzinfo
from types import ModuleType
from typing import TYPE_CHECKING, Any, Final, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import ConfigError, LoggingSettings

# TODO: drop legacy support for JsonFormatter
# TODO: simplify logging submodule

if TYPE_CHECKING:  # pragma: no cover - typing aid
    JsonFormatterBase = logging.Formatter
else:  # pragma: no cover - runtime resolution
    _json_module: ModuleType | None
    try:
        from pythonjsonlogger import json as _json_module
    except ImportError:  # pragma: no cover - json variant unavailable
        _json_module = None

    if _json_module is not None and hasattr(_json_module, "JsonFormatter"):
        JsonFormatterBase = cast(type[logging.Formatter], _json_module.JsonFormatter)
    else:
        from pythonjsonlogger import jsonlogger as _jsonlogger_module

        JsonFormatterBase = cast(
            type[logging.Formatter],
            _jsonlogger_module.JsonFormatter,  # type: ignore[attr-defined]
        )

JsonFormatter = JsonFormatterBase


class _TimezoneFormatterMixin:
    def __init__(self, *args: Any, tzinfo: tzinfo | None, **kwargs: Any) -> None:
        self._tzinfo = tzinfo
        super().__init__(*args, **kwargs)

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:  # noqa: N802
        tzinfo = self._tzinfo
        if tzinfo is None:
            timestamp = datetime.fromtimestamp(record.created).astimezone()
        else:
            timestamp = datetime.fromtimestamp(record.created, tzinfo)

        if datefmt:
            return timestamp.strftime(datefmt)
        return timestamp.isoformat()


if TYPE_CHECKING:  # pragma: no cover - inform type checkers about hierarchy
    class _JsonTimezoneFormatter(_TimezoneFormatterMixin, logging.Formatter):
        ...
else:
    class _JsonTimezoneFormatter(_TimezoneFormatterMixin, JsonFormatterBase):
        pass


class _PlainTimezoneFormatter(_TimezoneFormatterMixin, logging.Formatter):
    pass

DEFAULT_LOG_FIELDS: Final[str] = "%(asctime)s %(levelname)s %(name)s %(message)s"


def configure_logging(settings: LoggingSettings) -> None:
    level = settings.level_value()
    formatter = _build_formatter(settings)

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(formatter)
    handler.setLevel(level)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)

    logging.captureWarnings(True)


def _build_formatter(settings: LoggingSettings) -> logging.Formatter:
    format_template = settings.fmt or DEFAULT_LOG_FIELDS
    tzinfo = _resolve_timezone(settings)

    if settings.structured:
        return _JsonTimezoneFormatter(
            fmt=format_template,
            datefmt=settings.datefmt,
            tzinfo=tzinfo,
        )

    return _PlainTimezoneFormatter(
        fmt=format_template,
        datefmt=settings.datefmt,
        tzinfo=tzinfo,
    )


def _resolve_timezone(settings: LoggingSettings) -> tzinfo | None:
    if settings.use_utc:
        return UTC
    if settings.timezone:
        try:
            return ZoneInfo(settings.timezone)
        except ZoneInfoNotFoundError as exc:  # pragma: no cover - defensive branch
            raise ConfigError(f"Unknown timezone '{settings.timezone}'") from exc
    return None
