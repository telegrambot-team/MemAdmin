from __future__ import annotations

import secrets
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from redis.asyncio import Redis

from app.core.config import RedisSettings
from app.db.session import UnitOfWork
from app.services import dto


def generate_token(length_bytes: int = 16) -> str:
    """Generate random token suitable for Telegram deep links."""
    return secrets.token_urlsafe(length_bytes)


@dataclass(slots=True)
class DeepLinkCacheEntry:
    id: int
    channel_id: int
    expires_at: datetime | None
    usage_limit: int | None


class DeepLinkCache:
    """Helper around Redis for storing deep link metadata."""

    def __init__(self, redis: Redis, settings: RedisSettings) -> None:
        self._redis = redis
        self._settings = settings

    def _key(self, token: str) -> str:
        return f"{self._settings.cache_prefix}:{self._settings.deeplink_prefix}:{token}"

    async def store(self, link: dto.DeepLinkDTO) -> DeepLinkCacheEntry:
        entry = DeepLinkCacheEntry(
            id=link.id,
            channel_id=link.channel_id,
            expires_at=link.expires_at,
            usage_limit=link.usage_limit,
        )
        mapping: dict[str, object] = {
            "id": entry.id,
            "channel_id": entry.channel_id,
        }
        if entry.expires_at is not None:
            mapping["expires_at"] = entry.expires_at.isoformat()
        if entry.usage_limit is not None:
            mapping["usage_limit"] = entry.usage_limit

        key = self._key(link.token)
        await cast(Awaitable[Any], self._redis.hset(key, mapping=mapping))

        ttl = _compute_ttl(entry.expires_at)
        if ttl is not None:
            if ttl <= 0:
                await self._redis.delete(key)
            else:
                await self._redis.expire(key, ttl)
        return entry

    async def get(self, token: str) -> DeepLinkCacheEntry | None:
        raw = await cast(
            Awaitable[dict[bytes, bytes]], self._redis.hgetall(self._key(token))
        )
        if not raw:
            return None
        return _parse_cache_entry(raw)

    async def delete(self, token: str) -> None:
        await self._redis.delete(self._key(token))


async def issue_deep_link(
    uow: UnitOfWork,
    channel_id: int,
    *,
    cache: DeepLinkCache | None = None,
    expires_in: timedelta | None = None,
    usage_limit: int | None = None,
) -> dto.DeepLinkDTO:
    """Create a unique deep link token for the specified channel."""
    expires_at: datetime | None = None
    if expires_in is not None:
        expires_at = datetime.now(UTC) + expires_in

    while True:
        token = generate_token()
        existing = await uow.deep_links.get_by_token(token)
        if existing is None:
            link = await uow.deep_links.create(
                dto.DeepLinkCreate(
                    channel_id=channel_id,
                    token=token,
                    expires_at=expires_at,
                    usage_limit=usage_limit,
                )
            )
            if cache is not None:
                await cache.store(link)
            return link


async def ensure_cache_entry(
    uow: UnitOfWork,
    cache: DeepLinkCache,
    token: str,
) -> DeepLinkCacheEntry | None:
    """Retrieve cached entry or load from DB and populate cache."""
    entry = await cache.get(token)
    if entry is not None:
        return entry

    link = await uow.deep_links.get_by_token(token)
    if link is None:
        return None
    return await cache.store(link)


async def reserve_deep_link(
    uow: UnitOfWork,
    cache: DeepLinkCache,
    token: str,
) -> DeepLinkCacheEntry | None:
    """Validate deep-link token and reserve usage if allowed."""
    entry = await ensure_cache_entry(uow, cache, token)
    if entry is None:
        return None

    if _is_expired(entry.expires_at):
        await cache.delete(token)
        await uow.deep_links.delete(entry.id)
        return None

    if entry.usage_limit is None:
        return entry
    if entry.usage_limit <= 0:
        await cache.delete(token)
        await uow.deep_links.delete(entry.id)
        return None

    updated = await uow.deep_links.decrement_usage_limit(entry.id)
    if updated is None:
        await cache.delete(token)
        return DeepLinkCacheEntry(
            id=entry.id,
            channel_id=entry.channel_id,
            expires_at=entry.expires_at,
            usage_limit=0,
        )

    return await cache.store(updated)


def _parse_cache_entry(raw: dict[bytes, bytes]) -> DeepLinkCacheEntry | None:
    try:
        decode = {key.decode("utf-8"): value.decode("utf-8") for key, value in raw.items()}
        expires_at_str = decode.get("expires_at")
        expires_at = datetime.fromisoformat(expires_at_str) if expires_at_str else None
        usage_limit_str = decode.get("usage_limit")
        usage_limit = int(usage_limit_str) if usage_limit_str is not None else None
        return DeepLinkCacheEntry(
            id=int(decode["id"]),
            channel_id=int(decode["channel_id"]),
            expires_at=expires_at,
            usage_limit=usage_limit,
        )
    except (KeyError, ValueError):
        return None


def _compute_ttl(expires_at: datetime | None) -> int | None:
    if expires_at is None:
        return None
    delta = expires_at - datetime.now(UTC)
    return int(delta.total_seconds())


def _is_expired(expires_at: datetime | None) -> bool:
    return expires_at is not None and expires_at <= datetime.now(UTC)
