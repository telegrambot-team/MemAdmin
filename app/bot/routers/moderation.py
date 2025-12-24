from __future__ import annotations

import logging

from aiogram import Bot, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNotFound
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InaccessibleMessage, Message

from app.bot.context import BotContext
from app.bot.keyboards.moderation import ModerationAction, ModerationCallbackData
from app.bot.states import ModerationStates
from app.bot.utils import deeplink
from app.bot.utils.deeplink import DeepLinkCache
from app.bot.utils.media import send_submission_media
from app.bot.utils.users import ensure_user, format_user_display
from app.core.config import Settings
from app.db.models import SubmissionStatus
from app.db.session import UnitOfWork
from app.services import dto

logger = logging.getLogger("memadmin.bot.moderation")


def create_router(context: BotContext) -> Router:
    router = Router(name="moderation")
    cache = context.require_deep_link_cache()

    @router.callback_query(ModerationCallbackData.filter())
    async def process_moderation_callback(
        callback: CallbackQuery,
        callback_data: ModerationCallbackData,
        state: FSMContext,
        uow: UnitOfWork,
        settings: Settings,
    ) -> None:
        try:
            action = ModerationAction(callback_data.action)
        except ValueError:
            await callback.answer("Неизвестное действие.", show_alert=True)
            logger.warning(
                "Received moderation callback with invalid action",
                extra={
                    "raw_action": callback_data.action,
                    "submission_id": callback_data.submission_id,
                },
            )
            return

        submission = await uow.submissions.get(callback_data.submission_id)
        if submission is None:
            await callback.answer("Заявка не найдена или уже удалена.", show_alert=True)
            logger.warning(
                "Moderation callback for missing submission",
                extra={
                    "submission_id": callback_data.submission_id,
                    "action": action.value,
                },
            )
            return

        if submission.status != SubmissionStatus.pending:
            await callback.answer("Заявка уже обработана.", show_alert=True)
            if callback.message:
                await _safe_remove_markup(callback.message)
            logger.info(
                "Repeated moderation action ignored",
                extra={
                    "submission_id": submission.id,
                    "action": action.value,
                    "current_status": submission.status,
                },
            )
            return

        if callback.from_user is None:
            await callback.answer("Не удалось определить модератора.", show_alert=True)
            logger.error(
                "Callback without from_user data",
                extra={
                    "submission_id": submission.id,
                    "action": action.value,
                },
            )
            return

        moderator = await ensure_user(uow, callback.from_user, settings.bot)
        if action is ModerationAction.approve:
            await _handle_approval(callback, uow, submission, moderator, cache)
            return

        await _initiate_rejection(callback, state, submission, moderator)

    @router.message(ModerationStates.waiting_for_rejection_reason)
    async def process_rejection_reason(
        message: Message,
        state: FSMContext,
        uow: UnitOfWork,
        settings: Settings,
    ) -> None:
        if message.text is None:
            await message.answer("Пришлите текст с причиной отклонения.")
            return

        state_data = await state.get_data()
        raw_submission_id = state_data.get("submission_id")
        if raw_submission_id is None:
            await state.clear()
            await message.answer("Состояние модерации устарело. Попробуйте снова.")
            logger.warning(
                "Moderation state lost submission_id while waiting for reason",
                extra={
                    "chat_id": message.chat.id,
                    "user_id": message.from_user.id if message.from_user else None,
                },
            )
            return

        submission_id = int(raw_submission_id)
        submission = await uow.submissions.get(submission_id)
        if submission is None:
            await state.clear()
            await message.answer("Заявка не найдена или уже удалена.")
            logger.warning(
                "Moderator provided reason for missing submission",
                extra={"submission_id": submission_id},
            )
            return

        if submission.status != SubmissionStatus.pending:
            await state.clear()
            await message.answer("Заявка уже обработана.")
            logger.info(
                "Rejection reason ignored because submission is no longer pending",
                extra={
                    "submission_id": submission.id,
                    "current_status": submission.status,
                },
            )
            return

        if message.from_user is None:
            await message.answer("Не удалось определить модератора.")
            return

        moderator = await ensure_user(uow, message.from_user, settings.bot)
        reason = message.text.strip()
        if reason == "-":
            reason = ""

        updated = await uow.submissions.set_status(
            submission.id,
            status=SubmissionStatus.rejected,
            moderated_by=moderator.id,
        )

        await uow.audit_logs.log(
            dto.AuditLogCreate(
                entity="submission",
                action="rejected",
                payload={
                    "submission_id": submission.id,
                    "channel_id": submission.channel_id,
                    "moderator_id": moderator.id,
                    "reason": reason or None,
                },
            )
        )

        await state.clear()
        await message.answer(f"Заявка #{submission.id} отклонена.")
        logger.info(
            "Submission rejected",
            extra={
                "submission_id": submission.id,
                "moderator_id": moderator.id,
                "reason": reason or None,
            },
        )

        if message.bot:
            await _notify_submitter_rejection(
                message.bot,
                uow,
                updated or submission,
                reason,
            )

    return router


async def _handle_approval(
    callback: CallbackQuery,
    uow: UnitOfWork,
    submission: dto.SubmissionDTO,
    moderator: dto.UserDTO,
    cache: DeepLinkCache,
) -> None:
    bot = callback.bot
    if bot is None:  # pragma: no cover - defensive
        raise RuntimeError("Bot instance is not available in callback context")

    channel = await uow.channels.get(submission.channel_id)
    if channel is None:
        await callback.answer("Канал не найден.", show_alert=True)
        logger.error(
            "Channel missing while approving submission",
            extra={"submission_id": submission.id, "channel_id": submission.channel_id},
        )
        return

    try:
        link = await deeplink.issue_deep_link(uow, channel.id, cache=cache)
    except Exception:  # pragma: no cover - defensive
        logger.exception(
            "Failed to issue deep link for publication",
            extra={"submission_id": submission.id, "channel_id": channel.id},
        )
        await callback.answer("Не удалось подготовить ссылку для публикации.", show_alert=True)
        return

    submitter: dto.UserDTO | None = None
    if submission.submitted_by_user_id is not None:
        submitter = await uow.users.get(submission.submitted_by_user_id)

    bot_user = await bot.me()
    bot_username = bot_user.username or "unknown_bot"
    link_url = f"https://t.me/{bot_username}?start={link.token}"
    caption = _build_publication_caption(submission, submitter, link_url)

    try:
        await send_submission_media(
            bot,
            channel.tg_channel_id,
            media_type=submission.media_type,
            file_id=submission.file_id,
            caption=caption,
        )
    except (TelegramForbiddenError, TelegramNotFound):
        logger.warning(
            "Bot lacks permission to publish submission",
            extra={
                "submission_id": submission.id,
                "channel_id": channel.id,
                "moderator_id": moderator.id,
            },
        )
        await callback.answer(
            "Не удалось опубликовать пост: нет доступа к каналу.", show_alert=True
        )
        return
    except TelegramBadRequest:
        logger.exception(
            "Telegram rejected publication payload",
            extra={
                "submission_id": submission.id,
                "channel_id": channel.id,
                "moderator_id": moderator.id,
            },
        )
        await callback.answer("Ошибка публикации. Попробуйте позже.", show_alert=True)
        return
    except Exception:  # pragma: no cover - defensive
        logger.exception(
            "Unexpected error while publishing submission",
            extra={
                "submission_id": submission.id,
                "channel_id": channel.id,
                "moderator_id": moderator.id,
            },
        )
        await callback.answer("Непредвиденная ошибка при публикации.", show_alert=True)
        return

    updated = await uow.submissions.set_status(
        submission.id,
        status=SubmissionStatus.published,
        moderated_by=moderator.id,
    )

    await uow.audit_logs.log(
        dto.AuditLogCreate(
            entity="submission",
            action="published",
            payload={
                "submission_id": submission.id,
                "channel_id": channel.id,
                "moderator_id": moderator.id,
                "deep_link_id": link.id,
            },
        )
    )

    if callback.message:
        await _safe_remove_markup(callback.message)
        await callback.message.answer(
            f"Заявка #{submission.id} опубликована в канале «{channel.title}»."
        )
    await callback.answer("Заявка опубликована.")
    logger.info(
        "Submission published",
        extra={
            "submission_id": submission.id,
            "channel_id": channel.id,
            "moderator_id": moderator.id,
        },
    )

    if submitter and callback.bot:
        await _notify_submitter_approval(
            bot,
            submitter,
            updated or submission,
            channel,
            link_url,
        )


async def _initiate_rejection(
    callback: CallbackQuery,
    state: FSMContext,
    submission: dto.SubmissionDTO,
    moderator: dto.UserDTO,
) -> None:
    if callback.message:
        await _safe_remove_markup(callback.message)
    await state.set_state(ModerationStates.waiting_for_rejection_reason)
    await state.update_data(
        submission_id=submission.id,
    )
    await callback.answer("Введите причину отклонения.")
    if callback.message:
        await callback.message.answer(
            f"Укажите причину отклонения для заявки #{submission.id}. "
            "Отправьте «-» чтобы пропустить причину."
        )
    logger.info(
        "Awaiting rejection reason",
        extra={
            "submission_id": submission.id,
            "moderator_id": moderator.id,
        },
    )


async def _safe_remove_markup(message: Message | InaccessibleMessage) -> None:
    if not isinstance(message, Message):
        return
    try:
        await message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest:
        logger.debug(
            "Unable to remove reply markup (likely already updated)",
            extra={"message_id": message.message_id, "chat_id": message.chat.id},
        )


def _build_publication_caption(
    submission: dto.SubmissionDTO,
    submitter: dto.UserDTO | None,
    deep_link: str,
) -> str:
    parts: list[str] = []
    if submission.caption:
        parts.append(submission.caption)
        parts.append("")
    if submitter is not None:
        parts.append(f"Автор: {format_user_display(submitter)}")
    parts.append(f"Отправить свой мем: {deep_link}")
    return "\n".join(parts)


async def _notify_submitter_rejection(
    bot: Bot,
    uow: UnitOfWork,
    submission: dto.SubmissionDTO,
    reason: str | None,
) -> None:
    if submission.submitted_by_user_id is None:
        return

    recipient = await uow.users.get(submission.submitted_by_user_id)
    if recipient is None:
        return

    channel = await uow.channels.get(submission.channel_id)
    channel_title = channel.title if channel else "канала"

    lines = [
        f"Ваша заявка #{submission.id} для канала «{channel_title}» отклонена.",
    ]
    if reason:
        lines.append(f"Причина: {reason}")
    lines.append("Попробуйте отправить другой мем!")
    text = "\n".join(lines)

    try:
        await bot.send_message(recipient.tg_id, text)
    except (TelegramForbiddenError, TelegramNotFound):
        logger.warning(
            "Unable to notify submitter about rejection",
            extra={
                "submission_id": submission.id,
                "user_id": recipient.id,
                "tg_id": recipient.tg_id,
            },
        )
    except Exception:  # pragma: no cover - defensive
        logger.exception(
            "Unexpected error while notifying about rejection",
            extra={
                "submission_id": submission.id,
                "user_id": recipient.id,
            },
        )


async def _notify_submitter_approval(
    bot: Bot,
    submitter: dto.UserDTO,
    submission: dto.SubmissionDTO,
    channel: dto.ChannelDTO,
    deep_link: str,
) -> None:
    lines = [
        f"Ваша заявка #{submission.id} опубликована в канале «{channel.title}».",
        f"Поделиться ссылкой: {deep_link}",
    ]
    text = "\n".join(lines)
    try:
        await bot.send_message(submitter.tg_id, text)
    except (TelegramForbiddenError, TelegramNotFound):
        logger.info(
            "Submitter cannot be notified about approval",
            extra={
                "submission_id": submission.id,
                "user_id": submitter.id,
                "tg_id": submitter.tg_id,
            },
        )
    except Exception:  # pragma: no cover - defensive
        logger.exception(
            "Unexpected error while notifying about approval",
            extra={
                "submission_id": submission.id,
                "user_id": submitter.id,
            },
        )
