# MemAdmin Telegram Bot

Телеграм-бот на `aiogram` для сбора мемов через deep-link, модерации и публикации в каналы. Данные хранятся в PostgreSQL, состояние FSM и кэш токенов — в Redis, запуск через long polling.

## Возможности
- Регистрация каналов: бот фиксирует канал при выдаче прав администратора (`my_chat_member`), команда `/register` в личке проверяет права пользователя, назначает владельца и выдаёт deep-link для сбора мемов.
- Приём заявок: `/start <token>` резервирует deep-link (учитываются `expires_at` и `usage_limit`), принимает фото, видео, GIF (animation) и документы в пределах `bot.max_media_bytes`, сохраняет `submission` со статусом `pending` и пишет аудит.
- Доставка модераторам: все пользователи из `channel_admins` получают заявку с inline-кнопками ✅/❌, статус доставки отражается в аудит-логе.
- Модерация: ✅ публикует медиапост в канал с подписью (caption + автор + новая ссылка на бота), ставит статус `published` и уведомляет отправителя; ❌ запрашивает причину, ставит `rejected` и шлёт уведомление автору. Повторные нажатия для обработанных заявок игнорируются.
- Кэш deep-link в Redis: токены хранятся с TTL по `expires_at`, `usage_limit` уменьшается при резервировании, просроченные/исчерпанные записи удаляются из Redis и БД.
- Аудит и логи: `UpdateDumpMiddleware` пишет каждое обновление в таблицу `audit_logs` и структурные логи; при старте/остановке бот уведомляет `bot.superusers`.

## Стек
- Python 3.14, uv
- aiogram 3 (long polling), Redis FSM storage
- SQLAlchemy 2 (async) + asyncpg, Alembic
- Redis 7, PostgreSQL 16
- Pydantic 2, python-json-logger
- Ruff, mypy, black, isort, pytest/pytest-asyncio, testcontainers

## Быстрый старт (локально)
1. Установите Python 3.14 через `uv python install 3.14` и создайте окружение: `uv venv --python 3.14 --clear`.
2. Установите зависимости: `uv sync --dev`.
3. Скопируйте конфиг: `cp config.yaml.example config.yaml`, заполните `database.url`, `redis.url`, `bot.token` (при необходимости `bot.superusers`). Путь к конфигу можно задать через переменную `MEMADMIN_CONFIG_PATH`.
4. Запустите PostgreSQL и Redis (например, `docker compose up -d db redis`).
5. Примените миграции: `uv run alembic upgrade head`.
6. Запустите бота (long polling): `uv run start-bot` или `uv run python -m app.bot.main`.

## Конфигурация
- Порядок поиска: явный путь в `get_settings(...)` → переменная `MEMADMIN_CONFIG_PATH` → `config.yaml` в корне.
- `app`: `name`, `environment`.
- `logging`: `level`, `structured` (JSON), `use_utc`/`timezone`, `fmt`, `datefmt`.
- `database.url`: строка подключения к Postgres; sync-URL преобразуется в asyncpg.
- `redis`: `url`, префиксы `fsm_prefix`, `cache_prefix`, `deeplink_prefix`.
- `bot`: `token`, `superusers` (список ID или строка с ID через запятую), `max_media_bytes` (ограничение размера медиа в байтах).

## Сценарии бота
- **my_chat_member**: при получении прав администратора создаёт/обновляет запись канала; если есть инициатор, добавляет его в `channel_admins` как владельца.
- **/register** (только в личке): проверяет, что бот админ канала и пользователь — владелец/суперпользователь. Назначает владельца, при необходимости повышает роль, создаёт запись в `deep_links` и возвращает URL вида `https://t.me/<bot>?start=<token>`. Действия логируются как `registration/*`.
- **/start <token>**: резервирует deep-link (удаляет истёкшие/исчерпанные), ставит FSM в состояние ожидания медиа.
- **Отправка медиа**: принимаются `photo`, `video`, `animation`, `document`; по `bot.max_media_bytes` проверяется размер. Заявка сохраняется в `submissions` со статусом `pending`, аудит `submission.received`, пользователю отправляется подтверждение.
- **Доставка модераторам**: всем из `channel_admins` уходит сообщение с медиаконтентом и клавиатурой ✅/❌; при отсутствии модераторов пишется warning.
- **Модерация**: ✅ публикует в канал медиасообщение с подписью (оригинальный caption, автор, deep-link), статус `published`, уведомление отправителю; ❌ переводит FSM в ожидание причины, принимает текст (символ `-` чтобы пропустить), ставит статус `rejected`, уведомляет отправителя. Повторные действия по уже обработанной заявке удаляют клавиатуру и игнорируются.
- **Аудит**: каждое обновление фиксируется в `audit_logs` с `entity/action/payload`; отдельные записи добавляются при регистрации, получении медиа, доставке модераторам, публикации и отклонении.

## Данные
- Таблицы: `users`, `channels`, `channel_admins`, `deep_links`, `submissions`, `audit_logs`.
- Статусы: `ChannelStatus` (`active|inactive|archived`), `SubmissionStatus` (`pending|approved|rejected|published`), роли админов (`owner|moderator`).
- Поддерживаемые типы медиа в сценарии отправки: `photo`, `video`, `animation`, `document` (текст и иные типы отклоняются).

## Docker Compose
- Конфиг для контейнера: `config/docker.config.yaml` (укажите реальный `bot.token`).
- Запуск стека: `docker compose up --build` поднимает `bot`, `db`, `redis`.
- Миграции внутри контейнера: после старта базы выполните `docker compose run --rm bot alembic upgrade head` (используется `MEMADMIN_CONFIG_PATH=/app/config/config.yaml`).
- Логи выводятся в stdout контейнера в структурированном формате.

## Тесты
- `uv run pytest` — интеграционные тесты используют `testcontainers` (нужен доступный Docker и образы Postgres 16, Redis 7). Проверяются сценарии регистрации, приёма медиа, модерации, кэша deep-link и аудита.

## Пример логирования
```python
import logging

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()  # MEMADMIN_CONFIG_PATH или config.yaml
configure_logging(settings.logging)

logger = logging.getLogger("memadmin.demo")
logger.info("structured log sample", extra={"channel_id": 42, "status": "pending"})
```

Вывод:
```json
{"asctime": "...", "levelname": "INFO", "name": "memadmin.demo", "message": "structured log sample", "channel_id": 42, "status": "pending"}
```
> Для UTC включите `logging.use_utc` или задайте `logging.timezone` (например, `Europe/Moscow`).

## Полезные команды
- `make install` — `uv sync --dev`.
- `make format` / `make lint` / `make type-check` / `make test` / `make pre-commit`.
- `uv run start-bot` — запуск бота (команда `make run` оставлена для демонстрации `main.py` и логирования).
