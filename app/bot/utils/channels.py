from __future__ import annotations

from aiogram.types import Chat

from app.db.models import ChannelAdminRole
from app.db.session import UnitOfWork
from app.services import dto


async def ensure_channel_registered(
    uow: UnitOfWork,
    chat: Chat,
    added_by: dto.UserDTO | None = None,
) -> dto.ChannelDTO:
    """Create or refresh channel information when the bot becomes administrator."""
    title = chat.title or chat.username or f"channel-{chat.id}"
    existing = await uow.channels.get_by_tg_id(chat.id)
    if existing:
        updated = await uow.channels.update(existing.id, title=title)
        channel = updated or existing
    else:
        channel = await uow.channels.create(
            dto.ChannelCreate(
                tg_channel_id=chat.id,
                title=title,
            )
        )

    if added_by is not None:
        link = await uow.channel_admins.get_for_channel_and_user(channel.id, added_by.id)
        if link is None:
            await uow.channel_admins.assign(
                dto.ChannelAdminCreate(
                    channel_id=channel.id,
                    user_id=added_by.id,
                    role=ChannelAdminRole.owner,
                )
            )

    return channel

