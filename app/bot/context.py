from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings


@dataclass(slots=True)
class BotContext:
    settings: Settings
    session_factory: async_sessionmaker[AsyncSession]

