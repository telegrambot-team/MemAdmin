from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.fsm.storage.base import StorageKey
from aiogram.methods import TelegramMethod
from aiogram.types import Update, User
from app.bot.application import create_dispatcher
from app.bot.context import BotContext
from app.bot.states import SubmissionStates
from app.core.config import (
    AppSettings,
    BotSettings,
    DatabaseSettings,
    LoggingSettings,
    RedisSettings,
    Settings,
)
from app.db.models import ChannelAdminRole, MediaType, SubmissionStatus
from app.db.session import UnitOfWork
from app.services import dto

TEST_BOT_USERNAME = "memadmin_test_bot"


class DummySession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[tuple[str, dict[str, object]]] = []
        self._message_id = 1

    async def close(self) -> None:
        return None

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[Any],
        timeout: int | None = None,
    ) -> Any:
        method_name = getattr(method, "__api_method__", type(method).__name__)
        payload = method.model_dump(exclude_none=True)
        self.requests.append((method_name, payload))

        if method_name == "sendMessage":
            response_payload = {
                "message_id": self._message_id,
                "date": _now_ts(),
                "chat": {"id": payload.get("chat_id"), "type": "private"},
                "text": payload.get("text", ""),
                "from": {
                    "id": bot.id or 0,
                    "is_bot": True,
                    "first_name": bot._me.first_name if bot._me else "MemAdminTest",
                    "username": bot._me.username if bot._me else "memadmin_test_bot",
                },
            }
            self._message_id += 1
            return method.__returning__.model_validate(response_payload)

        return True

    async def stream_content(
        self,
        url: str,
        headers: dict[str, object] | None = None,
        timeout: int = 30,
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncIterator[bytes]:
        if False:
            yield b""


@pytest.fixture
def bot_settings(migrated_database_url: str, redis_url: str) -> Settings:
    return Settings(
        app=AppSettings(name="MemAdminTest", environment="testing"),
        logging=LoggingSettings(),
        database=DatabaseSettings(url=migrated_database_url),
        redis=RedisSettings(url=redis_url),
        bot=BotSettings(
            token="12345:TESTTOKEN",
            superusers=[],
            max_media_bytes=5120000,
        ),
    )


@pytest.fixture
def dispatcher(session_factory, bot_settings: Settings, redis_client):
    context = BotContext(settings=bot_settings, session_factory=session_factory)
    dp = create_dispatcher(context)
    return dp


@pytest_asyncio.fixture
async def test_bot(bot_settings: Settings) -> AsyncIterator[Bot]:
    session = DummySession()
    bot = Bot(token=bot_settings.bot.token, session=session)
    bot._me = User.model_validate(
        {
            "id": 999999,
            "is_bot": True,
            "first_name": "MemAdminTest",
            "username": TEST_BOT_USERNAME,
        }
    )
    yield bot
    await bot.session.close()


def _now_ts() -> int:
    return int(datetime.now(UTC).timestamp())


def _make_user(
    user_id: int,
    *,
    is_bot: bool = False,
    username: str | None = None,
    first_name: str = "Test",
) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": user_id,
        "is_bot": is_bot,
        "first_name": first_name,
    }
    if username:
        payload["username"] = username
    return payload


def _bot_identity(bot: Bot) -> dict[str, object]:
    username = bot._me.username if bot._me else "memadmin_test_bot"
    first_name = bot._me.first_name if bot._me else "MemAdminBot"
    return {
        "id": bot.id or 0,
        "is_bot": True,
        "first_name": first_name,
        "username": username,
    }


def _admin_capabilities(bot_user: dict[str, object]) -> dict[str, object]:
    return {
        "status": "administrator",
        "user": bot_user,
        "can_be_edited": False,
        "is_anonymous": False,
        "can_manage_chat": True,
        "can_delete_messages": True,
        "can_manage_video_chats": True,
        "can_restrict_members": True,
        "can_promote_members": True,
        "can_change_info": True,
        "can_invite_users": True,
        "can_post_stories": False,
        "can_edit_stories": False,
        "can_delete_stories": False,
        "can_post_messages": True,
        "can_edit_messages": True,
        "can_pin_messages": True,
        "can_manage_topics": True,
        "can_manage_direct_messages": False,
        "custom_title": None,
    }


def _make_my_chat_member_payload(
    update_id: int,
    *,
    bot: Bot,
    chat_id: int,
    chat_title: str,
    from_user: dict[str, object],
) -> dict[str, object]:
    bot_user = _bot_identity(bot)
    return {
        "update_id": update_id,
        "my_chat_member": {
            "chat": {"id": chat_id, "type": "channel", "title": chat_title},
            "from": from_user,
            "date": _now_ts(),
            "old_chat_member": {
                "status": "member",
                "user": bot_user,
            },
            "new_chat_member": _admin_capabilities(bot_user),
        },
    }


async def _process_update(dispatcher, bot: Bot, payload: dict[str, object]) -> None:
    update = Update.model_validate(payload) if not isinstance(payload, Update) else payload
    await dispatcher.feed_update(bot, update)


@pytest.mark.asyncio
async def test_registration_flow_success(
    dispatcher,
    test_bot: Bot,
    session_factory,
) -> None:
    owner_tg_id = 123456789
    channel_tg_id = -100987654321

    await _process_update(
        dispatcher,
        test_bot,
        _make_my_chat_member_payload(
            1,
            bot=test_bot,
            chat_id=channel_tg_id,
            chat_title="Test Channel",
            from_user=_make_user(owner_tg_id, username="channel_owner"),
        ),
    )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 2,
            "message": {
                "message_id": 10,
                "date": _now_ts(),
                "chat": {"id": owner_tg_id, "type": "private", "first_name": "Owner"},
                "from": _make_user(owner_tg_id, username="channel_owner"),
                "text": "/register",
                "entities": [{"type": "bot_command", "offset": 0, "length": 9}],
            },
        },
    )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 3,
            "message": {
                "message_id": 11,
                "date": _now_ts(),
                "chat": {"id": owner_tg_id, "type": "private", "first_name": "Owner"},
                "from": _make_user(owner_tg_id, username="channel_owner"),
                "text": str(channel_tg_id),
            },
        },
    )

    async with UnitOfWork(session_factory) as uow:
        channel = await uow.channels.get_by_tg_id(channel_tg_id)
        assert channel is not None
        assert channel.owner_user_id is not None

        admin_link = await uow.channel_admins.get_for_channel_and_user(
            channel.id,
            channel.owner_user_id,
        )
        assert admin_link is not None
        assert admin_link.role == ChannelAdminRole.owner

        tokens = await uow.deep_links.list_for_channel(channel.id)
        assert len(tokens) == 1

        logs = await uow.audit_logs.list(entity="registration")
        actions = {log.action for log in logs}
        assert {"started", "completed"} <= actions


@pytest.mark.asyncio
async def test_registration_denied_for_non_admin(
    dispatcher,
    test_bot: Bot,
    session_factory,
) -> None:
    channel_tg_id = -10000111222
    owner_tg_id = 321
    stranger_tg_id = 654

    await _process_update(
        dispatcher,
        test_bot,
        _make_my_chat_member_payload(
            10,
            bot=test_bot,
            chat_id=channel_tg_id,
            chat_title="Denied Channel",
            from_user=_make_user(owner_tg_id, username="owner"),
        ),
    )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 11,
            "message": {
                "message_id": 20,
                "date": _now_ts(),
                "chat": {"id": stranger_tg_id, "type": "private", "first_name": "Stranger"},
                "from": _make_user(stranger_tg_id, username="stranger"),
                "text": "/register",
                "entities": [{"type": "bot_command", "offset": 0, "length": 9}],
            },
        },
    )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 12,
            "message": {
                "message_id": 21,
                "date": _now_ts(),
                "chat": {"id": stranger_tg_id, "type": "private", "first_name": "Stranger"},
                "from": _make_user(stranger_tg_id, username="stranger"),
                "text": str(channel_tg_id),
            },
        },
    )

    async with UnitOfWork(session_factory) as uow:
        channel = await uow.channels.get_by_tg_id(channel_tg_id)
        assert channel is not None
        assert channel.owner_user_id is None

        logs = await uow.audit_logs.list(entity="registration")
        assert any(log.action == "permission_denied" for log in logs)


@pytest.mark.asyncio
async def test_submission_flow_success(
    dispatcher,
    test_bot: Bot,
    session_factory,
) -> None:
    channel_tg_id = -100200300400
    owner_tg_id = 9999
    user_tg_id = 7777
    token = "token123"

    # Prepare channel and deep link manually
    async with UnitOfWork(session_factory) as uow:
        owner = await uow.users.create(
            dto.UserCreate(
                tg_id=owner_tg_id,
                username="owneruser",
                first_name="Owner",
                is_admin=True,
            )
        )
        channel = await uow.channels.create(
            dto.ChannelCreate(
                tg_channel_id=channel_tg_id,
                title="Submission Channel",
                owner_user_id=owner.id,
            )
        )
        await uow.deep_links.create(
            dto.DeepLinkCreate(
                channel_id=channel.id,
                token=token,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 30,
            "message": {
                "message_id": 100,
                "date": _now_ts(),
                "chat": {"id": user_tg_id, "type": "private", "first_name": "Sender"},
                "from": _make_user(user_tg_id, username="sender"),
                "text": f"/start {token}",
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            },
        },
    )

    photo_file_id = "photo_file_id"
    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 31,
            "message": {
                "message_id": 101,
                "date": _now_ts(),
                "chat": {"id": user_tg_id, "type": "private", "first_name": "Sender"},
                "from": _make_user(user_tg_id, username="sender"),
                "photo": [
                    {
                        "file_id": photo_file_id,
                        "file_unique_id": "unique_photo",
                        "width": 800,
                        "height": 600,
                        "file_size": 1024,
                    }
                ],
                "caption": "Great meme",
            },
        },
    )

    async with UnitOfWork(session_factory) as uow:
        channel = await uow.channels.get_by_tg_id(channel_tg_id)
        assert channel is not None
        submissions = await uow.submissions.list_for_channel(channel.id)
        assert len(submissions) == 1
        submission = submissions[0]
        assert submission.media_type == MediaType.photo
        assert submission.file_id == photo_file_id
        assert submission.status == SubmissionStatus.pending
        assert submission.caption == "Great meme"

        logs = await uow.audit_logs.list(entity="submission")
        assert any(log.action == "received" for log in logs)


@pytest.mark.asyncio
async def test_submission_rejects_invalid_media(
    dispatcher,
    test_bot: Bot,
    session_factory,
) -> None:
    channel_tg_id = -100555666
    token = "invalid-test-token"
    user_tg_id = 8888

    async with UnitOfWork(session_factory) as uow:
        channel = await uow.channels.create(
            dto.ChannelCreate(
                tg_channel_id=channel_tg_id,
                title="Invalid Media Channel",
            )
        )
        await uow.deep_links.create(
            dto.DeepLinkCreate(channel_id=channel.id, token=token, usage_limit=None)
        )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 40,
            "message": {
                "message_id": 200,
                "date": _now_ts(),
                "chat": {"id": user_tg_id, "type": "private", "first_name": "User"},
                "from": _make_user(user_tg_id, username=f"user_limit_{user_tg_id}"),
                "text": f"/start {token}",
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            },
        },
    )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 41,
            "message": {
                "message_id": 201,
                "date": _now_ts(),
                "chat": {"id": user_tg_id, "type": "private", "first_name": "User"},
                "from": _make_user(user_tg_id, username=f"user_limit_{user_tg_id}"),
                "text": "just text",
            },
        },
    )

    oversized_size = 10_000_000
    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 42,
            "message": {
                "message_id": 202,
                "date": _now_ts(),
                "chat": {"id": user_tg_id, "type": "private", "first_name": "User"},
                "from": _make_user(user_tg_id, username=f"user_expire_{user_tg_id}"),
                "document": {
                    "file_id": "doc_file_id",
                    "file_unique_id": "doc_unique",
                    "file_name": "huge.doc",
                    "file_size": oversized_size,
                    "mime_type": "application/octet-stream",
                },
            },
        },
    )

    key = StorageKey(bot_id=test_bot.id, chat_id=user_tg_id, user_id=user_tg_id)
    state = await dispatcher.storage.get_state(key)
    assert state == SubmissionStates.waiting_for_media.state

    async with UnitOfWork(session_factory) as uow:
        channel = await uow.channels.get_by_tg_id(channel_tg_id)
        submissions = await uow.submissions.list_for_channel(channel.id) if channel else []
        assert submissions == []


@pytest.mark.asyncio
async def test_deep_link_usage_limit_enforced(
    dispatcher,
    test_bot: Bot,
    session_factory,
    bot_settings: Settings,
    redis_client,
) -> None:
    channel_tg_id = -100777888
    token = "limited-token"
    user_tg_id = 13579

    async with UnitOfWork(session_factory) as uow:
        channel = await uow.channels.create(
            dto.ChannelCreate(
                tg_channel_id=channel_tg_id,
                title="Limited Channel",
            )
        )
        await uow.deep_links.create(
            dto.DeepLinkCreate(
                channel_id=channel.id,
                token=token,
                usage_limit=1,
            )
        )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 50,
            "message": {
                "message_id": 301,
                "date": _now_ts(),
                "chat": {"id": user_tg_id, "type": "private", "first_name": "User"},
                "from": _make_user(user_tg_id, username="user_limit"),
                "text": f"/start {token}",
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            },
        },
    )

    key = StorageKey(bot_id=test_bot.id, chat_id=user_tg_id, user_id=user_tg_id)
    state = await dispatcher.storage.get_state(key)
    assert state == SubmissionStates.waiting_for_media.state

    redis_key = (
        f"{bot_settings.redis.cache_prefix}:{bot_settings.redis.deeplink_prefix}:{token}"
    )
    assert await redis_client.exists(redis_key) == 0

    async with UnitOfWork(session_factory) as uow:
        assert await uow.deep_links.get_by_token(token) is None

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 51,
            "message": {
                "message_id": 302,
                "date": _now_ts(),
                "chat": {"id": user_tg_id, "type": "private", "first_name": "User"},
                "from": _make_user(user_tg_id, username="user_limit"),
                "text": f"/start {token}",
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            },
        },
    )

    final_state = await dispatcher.storage.get_state(key)
    assert final_state is None

    assert test_bot.session.requests[-1][0] == "sendMessage"
    assert (
        test_bot.session.requests[-1][1]["text"] == "Ссылка недействительна или устарела."
    )


@pytest.mark.asyncio
async def test_deep_link_expiration_clears_cache_and_record(
    dispatcher,
    test_bot: Bot,
    session_factory,
    bot_settings: Settings,
    redis_client,
) -> None:
    channel_tg_id = -100444555
    token = "expired-token"
    user_tg_id = 24680

    async with UnitOfWork(session_factory) as uow:
        channel = await uow.channels.create(
            dto.ChannelCreate(
                tg_channel_id=channel_tg_id,
                title="Expired Channel",
            )
        )
        await uow.deep_links.create(
            dto.DeepLinkCreate(
                channel_id=channel.id,
                token=token,
                expires_at=datetime.now(UTC) - timedelta(minutes=1),
            )
        )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 60,
            "message": {
                "message_id": 401,
                "date": _now_ts(),
                "chat": {"id": user_tg_id, "type": "private", "first_name": "User"},
                "from": _make_user(user_tg_id, username="user_expire"),
                "text": f"/start {token}",
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            },
        },
    )

    redis_key = (
        f"{bot_settings.redis.cache_prefix}:{bot_settings.redis.deeplink_prefix}:{token}"
    )
    assert await redis_client.exists(redis_key) == 0

    async with UnitOfWork(session_factory) as uow:
        assert await uow.deep_links.get_by_token(token) is None

    assert test_bot.session.requests[-1][1]["text"] == "Ссылка недействительна или устарела."


@pytest.mark.asyncio
async def test_fsm_state_restored_from_redis(
    dispatcher,
    test_bot: Bot,
    session_factory,
    bot_settings: Settings,
) -> None:
    channel_tg_id = -100111222
    token = "persist-token"
    user_tg_id = 884422

    async with UnitOfWork(session_factory) as uow:
        channel = await uow.channels.create(
            dto.ChannelCreate(
                tg_channel_id=channel_tg_id,
                title="Persist Channel",
            )
        )
        await uow.deep_links.create(
            dto.DeepLinkCreate(
                channel_id=channel.id,
                token=token,
            )
        )

    await _process_update(
        dispatcher,
        test_bot,
        {
            "update_id": 70,
            "message": {
                "message_id": 501,
                "date": _now_ts(),
                "chat": {"id": user_tg_id, "type": "private", "first_name": "User"},
                "from": _make_user(user_tg_id, username=f"user_persist_{user_tg_id}"),
                "text": f"/start {token}",
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            },
        },
    )

    key = StorageKey(bot_id=test_bot.id, chat_id=user_tg_id, user_id=user_tg_id)
    state = await dispatcher.storage.get_state(key)
    assert state == SubmissionStates.waiting_for_media.state

    new_context = BotContext(settings=bot_settings, session_factory=session_factory)
    new_dispatcher = create_dispatcher(new_context)
    try:
        restored_state = await new_dispatcher.storage.get_state(key)
        assert restored_state == SubmissionStates.waiting_for_media.state
    finally:
        await new_dispatcher.storage.close()
