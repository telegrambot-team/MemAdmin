from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


class ModerationAction(StrEnum):
    approve = "approve"
    reject = "reject"


class ModerationCallbackData(CallbackData, prefix="mod"):
    submission_id: int
    action: str


def build_moderation_keyboard(submission_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="✅",
        callback_data=ModerationCallbackData(
            submission_id=submission_id,
            action=ModerationAction.approve.value,
        ).pack(),
    )
    builder.button(
        text="❌",
        callback_data=ModerationCallbackData(
            submission_id=submission_id,
            action=ModerationAction.reject.value,
        ).pack(),
    )
    builder.adjust(2)
    return builder.as_markup()
