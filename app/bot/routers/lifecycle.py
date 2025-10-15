from __future__ import annotations

import logging

from aiogram import Bot, Router

from app.core.config import Settings

from ..utils.notifications import notify_superusers

logger = logging.getLogger("memadmin.bot.lifecycle")


def create_router(settings: Settings) -> Router:
    router = Router(name="lifecycle")

    @router.startup()
    async def on_startup(bot: Bot) -> None:
        """Notify superusers about bot startup."""  # pragma: no cover - integration path
        bot_user = await bot.get_me()
        username = bot_user.username or "unknown"

        await notify_superusers(
            bot,
            settings.bot.superusers,
            f"MemAdmin bot (@{username}) is online (env: {settings.app.environment}).",
            logger=logger,
        )

    @router.shutdown()
    async def on_shutdown(bot: Bot) -> None:
        """Notify superusers about bot shutdown."""  # pragma: no cover - integration path
        bot_user = await bot.get_me()
        username = bot_user.username or "unknown"
        await notify_superusers(
            bot,
            settings.bot.superusers,
            f"MemAdmin bot (@{username}) is shutting down (env: {settings.app.environment}).",
            logger=logger,
        )

    return router
