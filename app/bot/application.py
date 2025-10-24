from __future__ import annotations

from aiogram import Dispatcher
from aiogram.fsm.storage.base import DefaultKeyBuilder
from aiogram.fsm.storage.redis import RedisStorage

from .context import BotContext
from .middlewares import SettingsMiddleware, UnitOfWorkMiddleware, UpdateDumpMiddleware
from .routers import register_routers
from .utils.deeplink import DeepLinkCache


def create_dispatcher(context: BotContext) -> Dispatcher:
    redis_settings = context.settings.redis
    key_builder = DefaultKeyBuilder(prefix=redis_settings.fsm_prefix, with_bot_id=True)
    storage = RedisStorage.from_url(redis_settings.url, key_builder=key_builder)
    context.redis = storage.redis
    context.deep_link_cache = DeepLinkCache(storage.redis, redis_settings)

    dispatcher = Dispatcher(storage=storage, events_isolation=storage.create_isolation())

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
