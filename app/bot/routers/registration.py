from __future__ import annotations

import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.bot.context import BotContext
from app.core.config import Settings
from app.db.models import ChannelAdminRole
from app.db.session import UnitOfWork
from app.services import dto

from ..states import RegistrationStates
from ..utils import deeplink
from ..utils.users import ensure_user

logger = logging.getLogger("memadmin.bot.registration")


def create_router(context: BotContext) -> Router:
    router = Router(name="registration")
    cache = context.require_deep_link_cache()

    @router.message(Command("register"))
    async def start_registration(
        message: Message,
        state: FSMContext,
        uow: UnitOfWork,
        settings: Settings,
    ) -> None:
        if message.from_user is None:
            return

        if message.chat.type != "private":
            logger.info(
                "/register rejected in non-private chat",
                extra={"chat_id": message.chat.id, "user_id": message.from_user.id},
            )
            await message.answer("Команда регистрации доступна только в личных сообщениях.")
            return

        user = await ensure_user(uow, message.from_user, settings.bot)
        logger.info(
            "Registration flow started",
            extra={"user_id": user.id, "tg_user_id": user.tg_id},
        )
        await state.set_state(RegistrationStates.waiting_for_channel)

        await uow.audit_logs.log(
            dto.AuditLogCreate(
                entity="registration",
                action="started",
                payload={"user_id": user.id},
            )
        )

        await message.answer(
            "Пришлите идентификатор канала (например, -1001234567890), "
            "в котором бот уже является администратором."
        )

    @router.message(RegistrationStates.waiting_for_channel)
    async def process_channel_identifier(
        message: Message,
        state: FSMContext,
        uow: UnitOfWork,
        settings: Settings,
    ) -> None:
        if message.text is None or message.from_user is None:
            return

        raw_channel_id = message.text.strip()
        logger.debug(
            "Registration channel id received",
            extra={"text": raw_channel_id, "user_id": message.from_user.id},
        )
        channel_id = _parse_channel_id(raw_channel_id)
        if channel_id is None:
            logger.warning(
                "Unable to parse channel id",
                extra={"payload": raw_channel_id, "user_id": message.from_user.id},
            )
            await message.answer("Не удалось распознать идентификатор канала. Попробуйте ещё раз.")
            return

        user = await ensure_user(uow, message.from_user, settings.bot)
        channel = await uow.channels.get_by_tg_id(channel_id)
        if channel is None:
            await state.clear()
            logger.warning(
                "Bot is not admin in provided channel",
                extra={"channel_tg_id": channel_id, "user_id": user.id},
            )
            await message.answer("Бот не найден среди администраторов указанного канала.")
            await uow.audit_logs.log(
                dto.AuditLogCreate(
                    entity="registration",
                    action="channel_missing",
                    payload={"user_id": user.id, "tg_channel_id": channel_id},
                )
            )
            return

        admin_link = await uow.channel_admins.get_for_channel_and_user(channel.id, user.id)
        has_admin_rights = admin_link is not None or user.tg_id in settings.bot.superusers
        if not has_admin_rights:
            await state.clear()
            logger.warning(
                "User has no admin rights for channel",
                extra={"channel_id": channel.id, "user_id": user.id},
            )
            await message.answer("У вас нет прав администратора этого канала.")
            await uow.audit_logs.log(
                dto.AuditLogCreate(
                    entity="registration",
                    action="permission_denied",
                    payload={"user_id": user.id, "channel_id": channel.id},
                )
            )
            return

        if admin_link is None:
            admin_link = await uow.channel_admins.assign(
                dto.ChannelAdminCreate(
                    channel_id=channel.id,
                    user_id=user.id,
                    role=ChannelAdminRole.owner,
                )
            )
            logger.info(
                "Assigned channel owner role",
                extra={"channel_id": channel.id, "user_id": user.id},
            )
        elif admin_link.role != ChannelAdminRole.owner:
            await uow.channel_admins.set_role(admin_link.id, ChannelAdminRole.owner)
            logger.info(
                "Elevated existing admin to owner",
                extra={"channel_id": channel.id, "user_id": user.id},
            )

        if channel.owner_user_id != user.id:
            await uow.channels.update(channel.id, owner_user_id=user.id)
            logger.debug(
                "Channel owner updated",
                extra={"channel_id": channel.id, "new_owner": user.id},
            )

        link = await deeplink.issue_deep_link(uow, channel.id, cache=cache)
        await uow.audit_logs.log(
            dto.AuditLogCreate(
                entity="registration",
                action="completed",
                payload={"user_id": user.id, "channel_id": channel.id, "deep_link_id": link.id},
            )
        )

        await state.clear()
        bot = message.bot
        if bot is None:  # pragma: no cover - defensive branch
            raise RuntimeError("Bot instance is not available in the context")

        bot_user = await bot.me()
        bot_username = bot_user.username or "unknown"

        deep_link_url = f"https://t.me/{bot_username}?start={link.token}"
        await message.answer(
            "Канал зарегистрирован. Поделитесь ссылкой для получения заявок: "
            f"{deep_link_url}"
        )
        logger.info(
            "Channel registered",
            extra={"channel_id": channel.id, "user_id": user.id, "deep_link_token": link.token},
        )

    return router


def _parse_channel_id(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None
