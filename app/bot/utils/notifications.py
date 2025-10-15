from __future__ import annotations

import logging
from collections.abc import Sequence

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramNotFound


async def notify_superusers(
    bot: Bot,
    superusers: Sequence[int],
    message: str,
    *,
    logger: logging.Logger,
) -> None:
    if not superusers:
        return
    for user_id in superusers:
        try:
            await bot.send_message(chat_id=user_id, text=message)
        except (TelegramForbiddenError, TelegramNotFound):
            logger.warning(
                "Unable to notify superuser",
                extra={"user_id": user_id, "message": message},
            )
        except Exception:  # pragma: no cover - defensive
            logger.exception(
                "Unexpected error while notifying superuser",
                extra={"user_id": user_id, "message": message},
            )

