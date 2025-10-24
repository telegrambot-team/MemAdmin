from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models
from app.services import dto


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: dto.UserCreate) -> dto.UserDTO:
        user = models.User(**data.model_dump())
        self._session.add(user)
        await self._session.flush()
        await self._session.refresh(user)
        return dto.UserDTO.model_validate(user)

    async def get(self, user_id: int) -> dto.UserDTO | None:
        instance = await self._session.get(models.User, user_id)
        if instance is None:
            return None
        return dto.UserDTO.model_validate(instance)

    async def get_by_tg_id(self, tg_id: int) -> dto.UserDTO | None:
        stmt = select(models.User).where(models.User.tg_id == tg_id)
        result = await self._session.execute(stmt)
        user = result.scalar_one_or_none()
        return dto.UserDTO.model_validate(user) if user else None

    async def list_admins(self) -> Sequence[dto.UserDTO]:
        stmt = select(models.User).where(models.User.is_admin.is_(True)).order_by(models.User.id)
        result = await self._session.execute(stmt)
        return [dto.UserDTO.model_validate(row) for row in result.scalars()]

    async def update(self, user_id: int, **fields: object) -> dto.UserDTO | None:
        instance = await self._session.get(models.User, user_id)
        if instance is None:
            return None
        for key, value in fields.items():
            if hasattr(instance, key):
                setattr(instance, key, value)
        await self._session.flush()
        await self._session.refresh(instance)
        return dto.UserDTO.model_validate(instance)

    async def delete(self, user_id: int) -> bool:
        instance = await self._session.get(models.User, user_id)
        if instance is None:
            return False
        await self._session.delete(instance)
        await self._session.flush()
        return True


class ChannelRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: dto.ChannelCreate) -> dto.ChannelDTO:
        channel = models.Channel(**data.model_dump())
        self._session.add(channel)
        await self._session.flush()
        await self._session.refresh(channel)
        return dto.ChannelDTO.model_validate(channel)

    async def get(self, channel_id: int) -> dto.ChannelDTO | None:
        instance = await self._session.get(models.Channel, channel_id)
        if instance is None:
            return None
        return dto.ChannelDTO.model_validate(instance)

    async def get_by_tg_id(self, tg_channel_id: int) -> dto.ChannelDTO | None:
        stmt = select(models.Channel).where(models.Channel.tg_channel_id == tg_channel_id)
        result = await self._session.execute(stmt)
        channel = result.scalar_one_or_none()
        return dto.ChannelDTO.model_validate(channel) if channel else None

    async def update(self, channel_id: int, **fields: object) -> dto.ChannelDTO | None:
        instance = await self._session.get(models.Channel, channel_id)
        if instance is None:
            return None
        for key, value in fields.items():
            if hasattr(instance, key):
                setattr(instance, key, value)
        await self._session.flush()
        await self._session.refresh(instance)
        return dto.ChannelDTO.model_validate(instance)

    async def delete(self, channel_id: int) -> bool:
        instance = await self._session.get(models.Channel, channel_id)
        if instance is None:
            return False
        await self._session.delete(instance)
        await self._session.flush()
        return True


class ChannelAdminRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def assign(self, data: dto.ChannelAdminCreate) -> dto.ChannelAdminDTO:
        admin = models.ChannelAdmin(**data.model_dump())
        self._session.add(admin)
        await self._session.flush()
        await self._session.refresh(admin)
        return dto.ChannelAdminDTO.model_validate(admin)

    async def list_for_channel(self, channel_id: int) -> Sequence[dto.ChannelAdminDTO]:
        stmt = select(models.ChannelAdmin).where(models.ChannelAdmin.channel_id == channel_id)
        result = await self._session.execute(stmt)
        return [dto.ChannelAdminDTO.model_validate(row) for row in result.scalars()]

    async def get_for_channel_and_user(
        self,
        channel_id: int,
        user_id: int,
    ) -> dto.ChannelAdminDTO | None:
        stmt = select(models.ChannelAdmin).where(
            models.ChannelAdmin.channel_id == channel_id, models.ChannelAdmin.user_id == user_id
        )
        result = await self._session.execute(stmt)
        admin = result.scalar_one_or_none()
        return dto.ChannelAdminDTO.model_validate(admin) if admin else None

    async def remove(self, channel_admin_id: int) -> bool:
        instance = await self._session.get(models.ChannelAdmin, channel_admin_id)
        if instance is None:
            return False
        await self._session.delete(instance)
        await self._session.flush()
        return True

    async def set_role(
        self,
        channel_admin_id: int,
        role: models.ChannelAdminRole,
    ) -> dto.ChannelAdminDTO | None:
        instance = await self._session.get(models.ChannelAdmin, channel_admin_id)
        if instance is None:
            return None
        instance.role = role
        await self._session.flush()
        await self._session.refresh(instance)
        return dto.ChannelAdminDTO.model_validate(instance)


class DeepLinkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: dto.DeepLinkCreate) -> dto.DeepLinkDTO:
        deep_link = models.DeepLink(**data.model_dump())
        self._session.add(deep_link)
        await self._session.flush()
        await self._session.refresh(deep_link)
        return dto.DeepLinkDTO.model_validate(deep_link)

    async def get_by_token(self, token: str) -> dto.DeepLinkDTO | None:
        stmt = select(models.DeepLink).where(models.DeepLink.token == token)
        result = await self._session.execute(stmt)
        deep_link = result.scalar_one_or_none()
        return dto.DeepLinkDTO.model_validate(deep_link) if deep_link else None

    async def list_for_channel(self, channel_id: int) -> Sequence[dto.DeepLinkDTO]:
        stmt = select(models.DeepLink).where(models.DeepLink.channel_id == channel_id)
        result = await self._session.execute(stmt)
        return [dto.DeepLinkDTO.model_validate(row) for row in result.scalars()]

    async def decrement_usage_limit(self, deep_link_id: int) -> dto.DeepLinkDTO | None:
        stmt = (
            select(models.DeepLink)
            .where(models.DeepLink.id == deep_link_id)
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        instance = result.scalar_one_or_none()
        if instance is None:
            return None
        if instance.usage_limit is None:
            return dto.DeepLinkDTO.model_validate(instance)
        if instance.usage_limit <= 1:
            await self._session.delete(instance)
            await self._session.flush()
            return None
        instance.usage_limit -= 1
        await self._session.flush()
        await self._session.refresh(instance)
        return dto.DeepLinkDTO.model_validate(instance)

    async def delete(self, deep_link_id: int) -> bool:
        instance = await self._session.get(models.DeepLink, deep_link_id)
        if instance is None:
            return False
        await self._session.delete(instance)
        await self._session.flush()
        return True


class SubmissionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: dto.SubmissionCreate) -> dto.SubmissionDTO:
        payload = data.model_dump()
        submission = models.Submission(**payload)
        self._session.add(submission)
        await self._session.flush()
        await self._session.refresh(submission)
        return dto.SubmissionDTO.model_validate(submission)

    async def get(self, submission_id: int) -> dto.SubmissionDTO | None:
        instance = await self._session.get(models.Submission, submission_id)
        if instance is None:
            return None
        return dto.SubmissionDTO.model_validate(instance)

    async def list_for_channel(self, channel_id: int) -> Sequence[dto.SubmissionDTO]:
        stmt = select(models.Submission).where(models.Submission.channel_id == channel_id)
        result = await self._session.execute(stmt)
        return [dto.SubmissionDTO.model_validate(row) for row in result.scalars()]

    async def set_status(
        self,
        submission_id: int,
        *,
        status: models.SubmissionStatus,
        moderated_by: int | None = None,
    ) -> dto.SubmissionDTO | None:
        instance = await self._session.get(models.Submission, submission_id)
        if instance is None:
            return None
        instance.status = status
        instance.moderated_by = moderated_by
        instance.moderated_at = datetime.now(UTC)
        await self._session.flush()
        await self._session.refresh(instance)
        return dto.SubmissionDTO.model_validate(instance)

    async def delete(self, submission_id: int) -> bool:
        instance = await self._session.get(models.Submission, submission_id)
        if instance is None:
            return False
        await self._session.delete(instance)
        await self._session.flush()
        return True


class AuditLogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def log(self, data: dto.AuditLogCreate) -> dto.AuditLogDTO:
        record = models.AuditLog(**data.model_dump())
        self._session.add(record)
        await self._session.flush()
        await self._session.refresh(record)
        return dto.AuditLogDTO.model_validate(record)

    async def list(self, entity: str | None = None) -> Sequence[dto.AuditLogDTO]:
        stmt = select(models.AuditLog).order_by(models.AuditLog.id)
        if entity:
            stmt = stmt.where(models.AuditLog.entity == entity)
        result = await self._session.execute(stmt)
        return [dto.AuditLogDTO.model_validate(row) for row in result.scalars()]

    async def truncate(self) -> None:
        await self._session.execute(delete(models.AuditLog))
        await self._session.flush()
