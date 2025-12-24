from __future__ import annotations

from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, Message

from app.db.models import MediaType


async def send_submission_media(
    bot: Bot,
    chat_id: int,
    *,
    media_type: MediaType,
    file_id: str,
    caption: str | None = None,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message:
    """Send submission payload to the specified chat preserving media type."""
    if media_type == MediaType.photo:
        return await bot.send_photo(
            chat_id=chat_id,
            photo=file_id,
            caption=caption,
            reply_markup=reply_markup,
        )
    if media_type == MediaType.video:
        return await bot.send_video(
            chat_id=chat_id,
            video=file_id,
            caption=caption,
            reply_markup=reply_markup,
        )
    if media_type == MediaType.animation:
        return await bot.send_animation(
            chat_id=chat_id,
            animation=file_id,
            caption=caption,
            reply_markup=reply_markup,
        )
    if media_type == MediaType.document:
        return await bot.send_document(
            chat_id=chat_id,
            document=file_id,
            caption=caption,
            reply_markup=reply_markup,
        )
    if media_type == MediaType.audio:
        return await bot.send_audio(
            chat_id=chat_id,
            audio=file_id,
            caption=caption,
            reply_markup=reply_markup,
        )

    # fallback to text messages when media is not supported
    text = caption or "Новое сообщение"
    return await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=reply_markup,
    )
