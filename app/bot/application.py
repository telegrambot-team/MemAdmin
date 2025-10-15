from __future__ import annotations

from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from .context import BotContext
from .middlewares import SettingsMiddleware, UnitOfWorkMiddleware, UpdateDumpMiddleware
from .routers import register_routers


def create_dispatcher(context: BotContext) -> Dispatcher:
    storage = MemoryStorage()
    dispatcher = Dispatcher(storage=storage)

    dispatcher.update.outer_middleware(
        UpdateDumpMiddleware(context.session_factory)
    )

    settings_middleware = SettingsMiddleware(context.settings)
    uow_middleware = UnitOfWorkMiddleware(context.session_factory)

    dispatcher.message.middleware(settings_middleware)
    dispatcher.message.middleware(uow_middleware)

    dispatcher.my_chat_member.middleware(settings_middleware)
    dispatcher.my_chat_member.middleware(uow_middleware)

    dispatcher.callback_query.middleware(settings_middleware)
    dispatcher.callback_query.middleware(uow_middleware)

    register_routers(dispatcher, context)
    return dispatcher
