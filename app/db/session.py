from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import TracebackType
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import DatabaseSettings

if TYPE_CHECKING:
    from app.db.repositories import (
        AuditLogRepository,
        ChannelAdminRepository,
        ChannelRepository,
        DeepLinkRepository,
        SubmissionRepository,
        UserRepository,
    )


def create_engine(database_url: str, *, echo: bool = False) -> AsyncEngine:
    """Create an async engine with sane defaults."""
    return create_async_engine(
        database_url,
        echo=echo,
        future=True,
        pool_pre_ping=True,
    )


def create_session_factory(
    engine: AsyncEngine,
    *,
    expire_on_commit: bool = False,
) -> async_sessionmaker[AsyncSession]:
    """Configure async session factory."""
    return async_sessionmaker(engine, expire_on_commit=expire_on_commit)


def build_session_factory(
    settings: DatabaseSettings,
    *,
    echo: bool = False,
) -> async_sessionmaker[AsyncSession]:
    """Helper to build factory using application settings."""
    engine = create_engine(settings.async_url(), echo=echo)
    return create_session_factory(engine)


class UnitOfWork:
    """Unit of work wrapping an async session."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> UnitOfWork:  # pragma: no cover - delegated to contextmanager
        await self._open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:  # pragma: no cover - delegated
        await self._close(commit=exc is None)

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("UnitOfWork session is not active")
        return self._session

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()

    @property
    def users(self) -> UserRepository:
        from app.db.repositories import UserRepository

        return UserRepository(self.session)

    @property
    def channels(self) -> ChannelRepository:
        from app.db.repositories import ChannelRepository

        return ChannelRepository(self.session)

    @property
    def channel_admins(self) -> ChannelAdminRepository:
        from app.db.repositories import ChannelAdminRepository

        return ChannelAdminRepository(self.session)

    @property
    def deep_links(self) -> DeepLinkRepository:
        from app.db.repositories import DeepLinkRepository

        return DeepLinkRepository(self.session)

    @property
    def submissions(self) -> SubmissionRepository:
        from app.db.repositories import SubmissionRepository

        return SubmissionRepository(self.session)

    @property
    def audit_logs(self) -> AuditLogRepository:
        from app.db.repositories import AuditLogRepository

        return AuditLogRepository(self.session)

    async def _open(self) -> None:
        if self._session is not None:
            raise RuntimeError("UnitOfWork is already active")
        self._session = self._session_factory()

    async def _close(self, *, commit: bool) -> None:
        if self._session is None:
            return
        try:
            if commit:
                await self._session.commit()
            else:
                await self._session.rollback()
        finally:
            await self._session.close()
            self._session = None


@asynccontextmanager
async def session_scope(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Simplified async context manager for ad-hoc session usage."""
    async with UnitOfWork(session_factory) as uow:
        yield uow.session
