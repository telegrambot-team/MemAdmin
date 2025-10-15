from __future__ import annotations

import json
import logging
from typing import Any

from aiogram import BaseMiddleware
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    Message,
    TelegramObject,
    Update,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import UnitOfWork
from app.services import dto


class UpdateDumpMiddleware(BaseMiddleware):
    """Middleware that logs every update into audit logs and structured logs."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        super().__init__()
        self._session_factory = session_factory
        self._logger = logger or logging.getLogger("memadmin.bot.update")

    async def __call__(
        self,
        handler: Any,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        try:
            result = await handler(event, data)
        except Exception as exc:
            await self._persist(event, data, handled=False, error=exc)
            raise
        else:
            await self._persist(
                event,
                data,
                handled=result is not UNHANDLED,
                error=None,
            )
            return result

    async def _persist(
        self,
        event: TelegramObject,
        data: dict[str, Any],
        *,
        handled: bool,
        error: Exception | None,
    ) -> None:
        update = event if isinstance(event, Update) else data.get("event_update")
        update_id = update.update_id if isinstance(update, Update) else None
        event_type, chat_id, from_user_id = _inspect_update(update, event)

        payload: dict[str, object] = {
            "update_id": update_id,
            "event_type": event_type,
            "chat_id": chat_id,
            "from_user_id": from_user_id,
            "handled": handled,
            "raw": self._serialize(event),
        }
        if error is not None:
            payload["error"] = repr(error)

        try:
            async with UnitOfWork(self._session_factory) as uow:
                await uow.audit_logs.log(
                    dto.AuditLogCreate(
                        entity="update",
                        action="handled" if handled else "unhandled",
                        payload=payload,
                    )
                )
        except Exception:  # pragma: no cover - defensive logging
            self._logger.exception("Failed to persist update in audit log", extra=payload)

        log_method = self._logger.info if handled else self._logger.warning
        message = "Update processed" if handled else "Update failed"
        log_method(message, extra=payload)

    @staticmethod
    def _serialize(event: TelegramObject) -> str:
        if hasattr(event, "model_dump"):
            return json.dumps(event.model_dump(mode="json", exclude_none=True), ensure_ascii=False)
        return repr(event)


def _inspect_update(
    update: Update | None,
    fallback_event: TelegramObject,
) -> tuple[str, int | None, int | None]:
    if isinstance(update, Update):
        if isinstance(update.message, Message):
            from_user = update.message.from_user
            return (
                "message",
                update.message.chat.id,
                from_user.id if from_user else None,
            )
        if isinstance(update.callback_query, CallbackQuery):
            from_user = update.callback_query.from_user
            chat = update.callback_query.message.chat if update.callback_query.message else None
            return (
                "callback_query",
                chat.id if chat else None,
                from_user.id if from_user else None,
            )
        if isinstance(update.my_chat_member, ChatMemberUpdated):
            from_user = update.my_chat_member.from_user
            return (
                "my_chat_member",
                update.my_chat_member.chat.id,
                from_user.id if from_user else None,
            )
    chat_id = getattr(getattr(fallback_event, "chat", None), "id", None)
    from_user_id = getattr(getattr(fallback_event, "from_user", None), "id", None)
    return (type(fallback_event).__name__, chat_id, from_user_id)
