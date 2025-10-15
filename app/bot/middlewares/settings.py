from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.core.config import Settings


# TODO: pass as dispatcher extra data, not using middleware

class SettingsMiddleware(BaseMiddleware):
    """Inject application settings into handler data."""

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self._settings = settings

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        data.setdefault("settings", self._settings)
        return await handler(event, data)
