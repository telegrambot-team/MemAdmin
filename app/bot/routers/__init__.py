from __future__ import annotations

from aiogram import Dispatcher

from app.bot.context import BotContext

from .lifecycle import create_router as create_lifecycle_router
from .moderation import create_router as create_moderation_router
from .registration import create_router as create_registration_router
from .start import create_router as create_start_router


def register_routers(dispatcher: Dispatcher, context: BotContext) -> None:
    dispatcher.include_router(create_lifecycle_router(context.settings))
    dispatcher.include_router(create_registration_router(context))
    dispatcher.include_router(create_start_router(context))
    dispatcher.include_router(create_moderation_router(context))
