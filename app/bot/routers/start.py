from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import ChatMemberUpdated, Message

from app.core.config import Settings
from app.db.models import MediaType
from app.db.session import UnitOfWork
from app.services import dto

from ..states import SubmissionStates
from ..utils.channels import ensure_channel_registered
from ..utils.users import ensure_user

logger = logging.getLogger("memadmin.bot.start")


@dataclass(slots=True)
class MediaPayload:
    media_type: MediaType
    file_id: str
    file_size: int


def create_router() -> Router:
    router = Router(name="start")

    @router.my_chat_member()
    async def handle_bot_membership(
        update: ChatMemberUpdated,
        uow: UnitOfWork,
        settings: Settings,
    ) -> None:
        new_status = update.new_chat_member.status
        if update.chat.type != "channel" or new_status != "administrator":
            logger.debug(
                "Ignored my_chat_member update",
                extra={"chat_id": update.chat.id, "status": new_status},
            )
            return

        from_user_dto = None
        if update.from_user:
            from_user_dto = await ensure_user(uow, update.from_user, settings.bot)

        channel = await ensure_channel_registered(uow, update.chat, from_user_dto)
        await uow.audit_logs.log(
            dto.AuditLogCreate(
                entity="channel",
                action="bot_promoted",
                payload={
                    "channel_id": channel.id,
                    "tg_channel_id": update.chat.id,
                    "by_user_id": from_user_dto.id if from_user_dto else None,
                },
            )
        )
        logger.info(
            "Bot promoted to administrator",
            extra={
                "channel_id": channel.id,
                "promoted_by": from_user_dto.id if from_user_dto else None,
            },
        )

    @router.message(CommandStart())
    async def handle_start_command(
        message: Message,
        state: FSMContext,
        uow: UnitOfWork,
        settings: Settings,
    ) -> None:
        if message.from_user is None:
            return

        user = await ensure_user(uow, message.from_user, settings.bot)
        args = _extract_command_argument(message.text)

        if args is None:
            await message.answer(
                "Привет! Используйте специальную ссылку канала, чтобы отправить мем."
            )
            logger.info(
                "Start command without token",
                extra={"user_id": user.id, "chat_id": message.chat.id},
            )
            return

        deep_link = await uow.deep_links.get_by_token(args)
        if deep_link is None or _is_token_expired(deep_link):
            await state.clear()
            await message.answer("Ссылка недействительна или устарела.")
            logger.warning(
                "Invalid or expired deep link",
                extra={"token": args, "user_id": user.id},
            )
            await uow.audit_logs.log(
                dto.AuditLogCreate(
                    entity="submission",
                    action="invalid_token",
                    payload={"user_id": user.id, "token": args},
                )
            )
            return

        await state.set_state(SubmissionStates.waiting_for_media)
        await state.update_data(channel_id=deep_link.channel_id, token=deep_link.token)
        logger.info(
            "Awaiting media from user",
            extra={"user_id": user.id, "channel_id": deep_link.channel_id},
        )
        await uow.audit_logs.log(
            dto.AuditLogCreate(
                entity="submission",
                action="awaiting_media",
                payload={"user_id": user.id, "channel_id": deep_link.channel_id},
            )
        )
        await message.answer(
            "Отправьте медиафайл (фото, видео, gif или документ) и при необходимости подпись."
        )

    @router.message(SubmissionStates.waiting_for_media)
    async def handle_submission_media(
        message: Message,
        state: FSMContext,
        uow: UnitOfWork,
        settings: Settings,
    ) -> None:
        if message.from_user is None:
            return

        payload = _extract_media_payload(message)
        if payload is None:
            logger.warning(
                "Unsupported media type received",
                extra={"user_id": message.from_user.id, "chat_id": message.chat.id, "message_id": message.message_id},
            )
            await message.answer("Это не похоже на поддерживаемый тип медиа. Попробуйте ещё раз.")
            return

        # TODO: remove all checks and settings regarding file size limit
        if payload.file_size and payload.file_size > settings.bot.max_media_bytes:
            logger.warning(
                "Media exceeds size limit",
                extra={
                    "user_id": message.from_user.id,
                    "chat_id": message.chat.id,
                    "size": payload.file_size,
                },
            )
            await message.answer("Файл слишком большой. Попробуйте уменьшить размер.")
            return

        state_data = await state.get_data()
        # TODO: where does it store this data?
        # TODO: what does this check mean?
        channel_id = state_data.get("channel_id")
        if channel_id is None:
            await state.clear()
            logger.warning(
                "Submission state expired",
                extra={"user_id": message.from_user.id, "chat_id": message.chat.id},
            )
            await message.answer("Сессия отправки истекла. Получите новую ссылку.")
            return

        user = await ensure_user(uow, message.from_user, settings.bot)
        submission = await uow.submissions.create(
            dto.SubmissionCreate(
                channel_id=channel_id,
                submitted_by_user_id=user.id,
                media_type=payload.media_type,
                file_id=payload.file_id,
                caption=message.caption,
            )
        )
        await uow.audit_logs.log(
            dto.AuditLogCreate(
                entity="submission",
                action="received",
            payload={
                "submission_id": submission.id,
                "channel_id": channel_id,
                "user_id": user.id,
            },
            )
        )
        await state.clear()
        await message.answer("Спасибо! Заявка сохранена и ожидает проверки.")
        logger.info(
            "Submission stored",
            extra={
                "submission_id": submission.id,
                "channel_id": channel_id,
                "user_id": user.id,
            },
        )
        # TODO: payload should be forwarded to the channel admin for approval at this point

    return router


def _extract_command_argument(text: str | None) -> str | None:
    if not text:
        return None
    parts = text.split(maxsplit=1)
    if len(parts) == 2:
        return parts[1].strip() or None
    return None


def _is_token_expired(deep_link: dto.DeepLinkDTO) -> bool:
    if deep_link.expires_at is None:
        return False
    return deep_link.expires_at <= datetime.now(UTC)


def _extract_media_payload(message: Message) -> MediaPayload | None:
    if message.photo:
        # TODO: just take message.photo[-1]
        best_photo = max(message.photo, key=lambda item: item.file_size or 0)
        return MediaPayload(
            media_type=MediaType.photo,
            file_id=best_photo.file_id,
            file_size=best_photo.file_size or 0,
        )
    if message.video:
        return MediaPayload(
            media_type=MediaType.video,
            file_id=message.video.file_id,
            file_size=message.video.file_size or 0,
        )
    if message.animation:
        return MediaPayload(
            media_type=MediaType.animation,
            file_id=message.animation.file_id,
            file_size=message.animation.file_size or 0,
        )
    if message.document:
        return MediaPayload(
            media_type=MediaType.document,
            file_id=message.document.file_id,
            file_size=message.document.file_size or 0,
        )
    return None
