from __future__ import annotations

import asyncio
import logging

from aiogram import Bot

from app.bot.application import create_dispatcher
from app.bot.context import BotContext
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import build_session_factory


async def run() -> None:
    settings = get_settings()
    configure_logging(settings.logging)

    session_factory = build_session_factory(settings.database)
    context = BotContext(settings=settings, session_factory=session_factory)

    dispatcher = create_dispatcher(context)
    bot = Bot(token=settings.bot.token, parse_mode="HTML")

    logger = logging.getLogger("memadmin.bot")
    logger.info("Starting bot polling", extra={"environment": settings.app.environment})
    await bot.delete_webhook(drop_pending_updates=True)
    try:
        await dispatcher.start_polling(bot)
    finally:
        await dispatcher.storage.close()
        await bot.session.close()
        logger.info("Bot stopped")


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
