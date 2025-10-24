from __future__ import annotations

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.utils.deeplink import DeepLinkCache
from app.core.config import Settings


@dataclass(slots=True)
class BotContext:
    settings: Settings
    session_factory: async_sessionmaker[AsyncSession]
    redis: Redis | None = None
    deep_link_cache: DeepLinkCache | None = None

    def require_redis(self) -> Redis:
        if self.redis is None:
            raise RuntimeError("Redis client is not initialized")
        return self.redis

    def require_deep_link_cache(self) -> DeepLinkCache:
        if self.deep_link_cache is None:
            raise RuntimeError("Deep link cache is not configured")
        return self.deep_link_cache
