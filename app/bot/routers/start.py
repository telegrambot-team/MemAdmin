from __future__ import annotations

import logging
from dataclasses import dataclass

from aiogram import Bot, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNotFound
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import ChatMemberUpdated, Message

from app.bot.context import BotContext
from app.core.config import Settings
from app.db.models import MediaType
from app.db.session import UnitOfWork
from app.services import dto

from ..keyboards.moderation import build_moderation_keyboard
from ..states import SubmissionStates
from ..utils import deeplink
from ..utils.channels import ensure_channel_registered
from ..utils.media import send_submission_media
from ..utils.users import ensure_user, format_user_display

logger = logging.getLogger("memadmin.bot.start")


@dataclass(slots=True)
class MediaPayload:
    media_type: MediaType
    file_id: str
    file_size: int


def create_router(context: BotContext) -> Router:
    router = Router(name="start")
    cache = context.require_deep_link_cache()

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

        entry = await deeplink.reserve_deep_link(uow, cache, args)
        if entry is None:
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
        await state.update_data(channel_id=entry.channel_id, token=args)
        logger.info(
            "Awaiting media from user",
            extra={
                "user_id": user.id,
                "channel_id": entry.channel_id,
                "remaining_usages": entry.usage_limit,
            },
        )
        await uow.audit_logs.log(
            dto.AuditLogCreate(
                entity="submission",
                action="awaiting_media",
                payload={
                    "user_id": user.id,
                    "channel_id": entry.channel_id,
                    "deep_link_id": entry.id,
                    "remaining_usages": entry.usage_limit,
                },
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
                extra={
                    "user_id": message.from_user.id,
                    "chat_id": message.chat.id,
                    "message_id": message.message_id,
                },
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
        bot_instance = message.bot
        if bot_instance is None:  # pragma: no cover - defensive branch
            logger.error(
                "Bot instance missing when dispatching submission to moderators",
                extra={
                    "submission_id": submission.id,
                    "channel_id": channel_id,
                    "user_id": user.id,
                },
            )
        else:
            await _dispatch_submission_to_moderators(
                bot_instance,
                uow,
                submission,
                submitter=user,
            )

    return router


async def _dispatch_submission_to_moderators(
    bot: Bot,
    uow: UnitOfWork,
    submission: dto.SubmissionDTO,
    *,
    submitter: dto.UserDTO | None,
) -> None:
    channel = await uow.channels.get(submission.channel_id)
    if channel is None:
        logger.error(
            "Channel missing for submission during moderation dispatch",
            extra={"submission_id": submission.id, "channel_id": submission.channel_id},
        )
        return

    admin_links = await uow.channel_admins.list_for_channel(channel.id)
    if not admin_links:
        logger.warning(
            "No moderators registered for channel",
            extra={"submission_id": submission.id, "channel_id": channel.id},
        )
        return

    caption = _build_moderation_caption(channel, submission, submitter)
    markup = build_moderation_keyboard(submission.id)
    delivered = 0

    for admin_link in admin_links:
        admin_user = await uow.users.get(admin_link.user_id)
        if admin_user is None:
            continue
        try:
            await send_submission_media(
                bot,
                admin_user.tg_id,
                media_type=submission.media_type,
                file_id=submission.file_id,
                caption=caption,
                reply_markup=markup,
            )
            delivered += 1
        except (TelegramForbiddenError, TelegramNotFound):
            logger.warning(
                "Moderator cannot be reached",
                extra={
                    "submission_id": submission.id,
                    "moderator_user_id": admin_user.id,
                    "tg_id": admin_user.tg_id,
                },
            )
        except TelegramBadRequest:
            logger.exception(
                "Telegram rejected moderation message payload",
                extra={
                    "submission_id": submission.id,
                    "moderator_user_id": admin_user.id,
                    "tg_id": admin_user.tg_id,
                },
            )
        except Exception:  # pragma: no cover - defensive
            logger.exception(
                "Unexpected error while notifying moderator",
                extra={
                    "submission_id": submission.id,
                    "moderator_user_id": admin_user.id,
                    "tg_id": admin_user.tg_id,
                },
            )

    if delivered:
        await uow.audit_logs.log(
            dto.AuditLogCreate(
                entity="submission",
                action="moderation_dispatched",
                payload={
                    "submission_id": submission.id,
                    "channel_id": channel.id,
                    "notified": delivered,
                },
            )
        )
        logger.info(
            "Submission dispatched for moderation",
            extra={
                "submission_id": submission.id,
                "channel_id": channel.id,
                "notified_moderators": delivered,
            },
        )
    else:
        logger.warning(
            "Submission was not delivered to any moderator",
            extra={
                "submission_id": submission.id,
                "channel_id": channel.id,
                "moderators_registered": len(admin_links),
            },
        )


def _build_moderation_caption(
    channel: dto.ChannelDTO,
    submission: dto.SubmissionDTO,
    submitter: dto.UserDTO | None,
) -> str:
    parts: list[str] = [
        f"Заявка #{submission.id} для канала «{channel.title}»",
    ]
    if submitter is not None:
        parts.append(f"Отправил: {format_user_display(submitter)}")
    if submission.caption:
        parts.append("")
        parts.append(submission.caption)
    parts.append("")
    parts.append("Выберите действие:")
    return "\n".join(parts)


def _extract_command_argument(text: str | None) -> str | None:
    if not text:
        return None
    parts = text.split(maxsplit=1)
    if len(parts) == 2:
        return parts[1].strip() or None
    return None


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
