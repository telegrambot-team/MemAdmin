from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

import pytest
from app.db.models import (
    ChannelAdminRole,
    ChannelStatus,
    MediaType,
    SubmissionStatus,
)
from app.db.session import UnitOfWork
from app.services import dto


def _tg_id() -> int:
    return int(uuid4().int % 10_000_000_000_000)

def _unique(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:8]}"


@pytest.mark.asyncio
async def test_user_repository_crud(uow_factory: Callable[[], UnitOfWork]) -> None:
    async with uow_factory() as uow:
        created = await uow.users.create(
            dto.UserCreate(
                tg_id=_tg_id(),
                username=_unique("user_repo_test"),
                first_name="User",
                last_name="Tester",
            )
        )

        fetched = await uow.users.get(created.id)
        assert fetched is not None
        assert fetched.tg_id == created.tg_id

        await uow.users.update(created.id, is_admin=True)
        admins = await uow.users.list_admins()
        assert any(admin.id == created.id for admin in admins)

        deleted = await uow.users.delete(created.id)
        assert deleted is True
        assert await uow.users.get(created.id) is None


@pytest.mark.asyncio
async def test_channel_repository_and_admins(uow_factory: Callable[[], UnitOfWork]) -> None:
    async with uow_factory() as uow:
        owner = await uow.users.create(
            dto.UserCreate(
                tg_id=_tg_id(),
                username=_unique("channel_owner"),
                first_name="Channel",
                last_name="Owner",
            )
        )
        channel = await uow.channels.create(
            dto.ChannelCreate(
                tg_channel_id=_tg_id(),
                title="Memes Channel",
                owner_user_id=owner.id,
                invite_link="https://t.me/memes",
                status=ChannelStatus.active,
            )
        )

        fetched = await uow.channels.get_by_tg_id(channel.tg_channel_id)
        assert fetched is not None
        assert fetched.title == "Memes Channel"

        updated = await uow.channels.update(channel.id, status=ChannelStatus.inactive)
        assert updated is not None and updated.status == ChannelStatus.inactive

        link = await uow.channel_admins.assign(
            dto.ChannelAdminCreate(
                channel_id=channel.id,
                user_id=owner.id,
                role=ChannelAdminRole.owner,
            )
        )
        admins = await uow.channel_admins.list_for_channel(channel.id)
        assert any(admin.id == link.id for admin in admins)

        removed = await uow.channel_admins.remove(link.id)
        assert removed is True

        await uow.channels.delete(channel.id)
        await uow.users.delete(owner.id)


@pytest.mark.asyncio
async def test_deep_link_repository(uow_factory: Callable[[], UnitOfWork]) -> None:
    async with uow_factory() as uow:
        owner = await uow.users.create(
            dto.UserCreate(
                tg_id=_tg_id(),
                username=_unique("deep_link_owner"),
                first_name="Deep",
                last_name="Owner",
            )
        )
        channel = await uow.channels.create(
            dto.ChannelCreate(
                tg_channel_id=_tg_id(),
                title="Deep Link Channel",
                owner_user_id=owner.id,
            )
        )

        created = await uow.deep_links.create(
            dto.DeepLinkCreate(channel_id=channel.id, token="token-123", usage_limit=10)
        )
        fetched = await uow.deep_links.get_by_token("token-123")
        assert fetched is not None
        assert fetched.channel_id == channel.id

        links = await uow.deep_links.list_for_channel(channel.id)
        assert len(links) == 1

        deleted = await uow.deep_links.delete(created.id)
        assert deleted is True

        await uow.channels.delete(channel.id)
        await uow.users.delete(owner.id)


@pytest.mark.asyncio
async def test_submission_repository(uow_factory: Callable[[], UnitOfWork]) -> None:
    async with uow_factory() as uow:
        moderator = await uow.users.create(
            dto.UserCreate(
                tg_id=_tg_id(),
                username=_unique("moderator"),
                first_name="Mod",
                last_name="Erator",
                is_admin=True,
            )
        )
        submitter = await uow.users.create(
            dto.UserCreate(
                tg_id=_tg_id(),
                username=_unique("submitter"),
                first_name="Sub",
                last_name="Mitter",
            )
        )
        channel = await uow.channels.create(
            dto.ChannelCreate(
                tg_channel_id=_tg_id(),
                title="Submission Channel",
                owner_user_id=moderator.id,
            )
        )

        created = await uow.submissions.create(
            dto.SubmissionCreate(
                channel_id=channel.id,
                submitted_by_user_id=submitter.id,
                media_type=MediaType.photo,
                file_id="file_123",
                caption="Look at this meme",
            )
        )
        assert created.status == SubmissionStatus.pending

        updated = await uow.submissions.set_status(
            created.id,
            status=SubmissionStatus.approved,
            moderated_by=moderator.id,
        )
        assert updated is not None
        assert updated.status == SubmissionStatus.approved
        assert updated.moderated_by == moderator.id
        assert updated.moderated_at is not None

        submissions = await uow.submissions.list_for_channel(channel.id)
        assert len(submissions) == 1

        deleted = await uow.submissions.delete(created.id)
        assert deleted is True

        await uow.channels.delete(channel.id)
        await uow.users.delete(moderator.id)
        await uow.users.delete(submitter.id)


@pytest.mark.asyncio
async def test_audit_log_repository(uow_factory: Callable[[], UnitOfWork]) -> None:
    async with uow_factory() as uow:
        await uow.audit_logs.truncate()
        await uow.audit_logs.log(
            dto.AuditLogCreate(entity="user", action="register", payload={"id": 1})
        )
        await uow.audit_logs.log(
            dto.AuditLogCreate(entity="submission", action="approve", payload={"id": 2})
        )

        user_logs = await uow.audit_logs.list(entity="user")
        assert len(user_logs) == 1
        assert user_logs[0].action == "register"

        all_logs = await uow.audit_logs.list()
        assert len(all_logs) == 2

        await uow.audit_logs.truncate()
