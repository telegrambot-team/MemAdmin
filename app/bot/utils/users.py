from __future__ import annotations

from aiogram.types import User as TelegramUser

from app.core.config import BotSettings
from app.db.session import UnitOfWork
from app.services import dto


async def ensure_user(uow: UnitOfWork, tg_user: TelegramUser, settings: BotSettings) -> dto.UserDTO:
    """Create or update a user record based on Telegram user information."""
    is_admin = tg_user.id in settings.superusers
    create_payload = dto.UserCreate(
        tg_id=tg_user.id,
        username=tg_user.username,
        first_name=tg_user.first_name or "Unknown",
        last_name=tg_user.last_name,
        is_admin=is_admin,
    )

    existing = await uow.users.get_by_tg_id(tg_user.id)
    if existing:
        updated = await uow.users.update(
            existing.id,
            username=create_payload.username,
            first_name=create_payload.first_name,
            last_name=create_payload.last_name,
            is_admin=is_admin or existing.is_admin,
        )
        return updated or existing

    return await uow.users.create(create_payload)


def format_user_display(user: dto.UserDTO) -> str:
    """Return a readable reference to the user suitable for messages."""
    if user.username:
        return f"@{user.username}"
    name_parts = [user.first_name]
    if user.last_name:
        name_parts.append(user.last_name)
    name = " ".join(part for part in name_parts if part)
    return f"{name or 'Пользователь'} (ID: {user.tg_id})"
