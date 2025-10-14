# MemAdmin Telegram Bot Project Plan

## Используемый стек:
python 3.13, uv, aiogram, pyproject.toml, postgreSQL, grafana, loki, prometheus, ruff lint + ruff format, SQLAlchemy, yaml-config.

## Быстрый старт
1. Установите Python 3.13 при помощи `uv python install 3.13` (нужно один раз).
2. Создайте виртуальное окружение: `uv venv --python 3.13 --clear`.
3. Установите зависимости и dev-инструменты: `uv sync --dev`.
4. Скопируйте пример конфигурации: `cp config.yaml.example config.yaml` и при необходимости отредактируйте.
5. Заполните секцию `database.url` в `config.yaml`, указав строку подключения к PostgreSQL (например `postgresql+asyncpg://user:pass@localhost:5432/memadmin`).
6. Примените миграции: `alembic upgrade head`.
7. Проверьте качество кода: `make pre-commit`.
8. Запустите тесты: `make test` или приложение: `make run`.

### Пример логирования

```python
import logging

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings("config.yaml")
configure_logging(settings.logging)

logger = logging.getLogger("memadmin.demo")
logger.info("structured log sample", extra={"channel_id": 42, "status": "pending"})
```

Вывод в консоль:

```json
{"asctime": "2025-01-19T12:34:56+0300", "levelname": "INFO", "name": "memadmin.demo", "message": "structured log sample", "channel_id": 42, "status": "pending"}
```

> По умолчанию форматтер использует локальную таймзону. Чтобы переключиться на UTC или указать конкретный регион, измените поля `logging.use_utc` и `logging.timezone` в `config.yaml`.

## Goal
- Построить асинхронного бота на Python с `aiogram`, который постит мемы в заданные каналы, и даёт в подписи уникальную для канала ссылку на себя для отправки мемов админу в предложку.
- Обеспечить регистрацию и администрирование каналов в боте, маршрутизацию пользовательского контента по аргументам `/start`, модерацию медиаконтента и безопасную автоматическую публикацию.

## Основные пользовательские сценарии
1. **Регистрация канала**: владелец канала вызывает команду, привязывает канал к боту, бот проверяет что он может постить в канал.
2. **Сбор контента**: подписчики переходят по индивидуальной ссылке (с аргументом), бот определяет связанный канал, просит прислать фото/видео и caption.
3. **Модерация**: бот пересылает заявку администраторам канала, добавляет inline-кнопки «✅ Опубликовать» и «❌ Отклонить», логирует действия.
4. **Публикация**: при подтверждении бот отправляет медиа в целевой канал с подписью, включающей ссылку на канал и deep-link на бота для привлечения новых отправителей.

## Архитектура
- **Бот-приложение**: `aiogram` (v3+) с диспетчером, роутерами по доменам (`auth`, `channels`, `submissions`, `admin`).
- **Слой сервисов**: бизнес-логика для регистрации каналов, выдачи deep-link токенов, обработки заявок и публикаций.
- **Доступ к данным**: `asyncpg` + `SQLAlchemy 2.0` ORM/SQLModel; транзакционный Unit of Work, репозитории с интерфейсами.
- **Task-handling**: использование `aiogram` BackgroundTasks/CallbackQueryHandler; для отложенных постов можно внедрить `APScheduler`.
- **Состояния**: FSM из `aiogram.fsm` для пошаговых сценариев (регистрация, загрузка контента).
- **Интеграции**: Telegram Bot API + long polling
- **Observability**: настроенные logging модуль который будет печатать логи с точностью до милисекунд и таймзоной, сбор логов через promtail и вывод в графану, opentelemetry + Prometheus-плагин для метрик.

## Хранилище данных
- **PostgreSQL** для структурированных данных.
- **Redis** для FSM состояний, rate limiting, кэширования deep-link токенов и хранения отложенных задач.
- Для хранения фото и ведео полученных внутри телеграма использовать file_id.

### Основные таблицы
| Таблица | Назначение | Ключевые поля |
| --- | --- | --- |
| `users` | Авторизованные пользователи бота | `id`, `tg_id`, `username`, `first_name`, `is_admin` |
| `channels` | Управляемые каналы | `id`, `tg_channel_id`, `title`, `owner_user_id`, `invite_link`, `status` |
| `channel_admins` | Администраторы каналов (могут модерировать) | `id`, `channel_id`, `user_id`, `role` |
| `deep_links` | Аргументы `/start`, привязанные к каналу | `id`, `channel_id`, `token`, `expires_at`, `usage_limit` |
| `submissions` | Поступивший контент | `id`, `channel_id`, `submitted_by_user_id`, `media_type`, `file_id`, `caption`, `status`, `created_at`, `moderated_at`, `moderated_by` |
| `audit_logs` | История действий (регистрация, модерация) | `id`, `entity`, `action`, `payload`, `created_at` |

### Событийные статусы заявок
- `pending`: заявка создана, ожидает решения.
- `approved`: подтверждена, отправлена в канал.
- `rejected`: отклонена.
- `failed`: ошибка доставки в канал (содержится retry-механизм).

## Потоки данных
1. **Регистрация канала**
   - Администратор канала инициирует `/register`.
   - Бот проверяет права (`getChatMember`), сохраняет канал и создает deep-link токен.
   - Возвращается ссылка `https://t.me/<bot>?start=<token>` плюс инструкции.
2. **Поступление медиа**
   - Пользователь приходит по deep-link → `start` handler.
   - FSM запрашивает и валидирует медиа (ограничение форматов, размера, наличие подписи).
   - Бот сохраняет `submission` со статусом `pending`.
3. **Модерация**
   - Всем администраторам канала уходит сообщение с инлайн-кнопками (callback data включает `submission_id`).
   - При клике «✅» вызывается сервис `ApproveSubmission`, который публикует пост, обновляет статус, добавляет ссылку на канал и deep-link.
   - При клике «❌» статус меняется на `rejected`, пользователю можно отправить ответ с причинами.

## Структура проекта
```
memadmin/
├── app/
│   ├── core/
│   │   ├── config.py
│   │   ├── logging.py
│   │   └── container.py          # Dependency injection (например, `punq` / `wired`)
│   ├── bot/
│   │   ├── main.py               # Точка входа aiogram
│   │   ├── middlewares/
│   │   ├── handlers/
│   │   │   ├── start.py
│   │   │   ├── registration.py
│   │   │   ├── submissions.py
│   │   │   └── moderation.py
│   │   ├── keyboards/
│   │   └── states/
│   ├── services/
│   │   ├── channels.py
│   │   ├── submissions.py
│   │   └── notifications.py
│   ├── repositories/
│   │   ├── base.py
│   │   ├── channels.py
│   │   └── submissions.py
│   ├── models/                   # SQLAlchemy модели / схемы Pydantic
│   ├── db/
│   │   ├── migrations/           # Alembic
│   │   └── session.py
│   ├── api/                      # (опционально) веб-хуки FastAPI и health-check
│   └── utils/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
├── scripts/                      # dev-сценарии, например, генерация deep-link
├── pyproject.toml
├── README.md
```

## Конфигурация и секреты
- Для конфигурирования используй yaml файлы, конфиг представляй в виде pydantic-класса, для каждой группы конфигов - свой класс
- Для администраторов бота хранить список `SUPERUSERS` (через запятую).

## Качество кода и инструменты
- **Packaging**: `uv` для зависимостей и виртуального окружения.
- **Форматирование**: `ruff format` (line-length 88) + `isort` (profile black).
- **Статический анализ**: `ruff` (заменяет `flake8` + правила isort), настройки в `pyproject.toml`.
- **Типизация**: `mypy` с `strict` для сервисного слоя.
- **Безопасность**: `bandit` и `pip-audit` 

## Тестирование
- **Unit-тесты**: бизнес-логика сервисов, FSM сценариев (использовать `aiogram-client` и фикстуры).
- **Integration**: тесты репозиториев с `pytest-asyncio` и `postgresql` test container.

## Локальная разработка
- Docker Compose с сервисами: `bot`, `db`, `redis`. Используй профили чтобы не запускать promtail, loki, prometheus и grafana в dev-окружении. 
- Use `.devcontainer` / `Makefile` для команд (`make lint`, `make test`, `make run`).

## Безопасность и доступы
- Проверять, что бот является админом нужных каналов (`can_post_messages`).
- Ограничивать команды регистрациям (`channel_admins`).
- Deep-link токены должны быть одноразовыми/ограниченными по времени.
- Rate limiting на пользователя/канал (Redis) для защиты от спама.
- Логировать подозрительные активности, уведомлять суперюзеров.

## Дорожная карта внедрения
1. **Bootstrap проекта**: настроить `uv, pyproject.toml`, базовую структуру, конфиг бота.
2. **Интеграция с БД**: модели, миграции alembic, репозитории.
3. **Регистрация каналов**: handlers, проверки прав, генерация deep-link.
4. **Обработчик `/start`**: FSM, сохранение заявок.
5. **Модерация**: уведомить администраторов, обработать callback, отправить пост в канал.
6. **Уведомления**: обратная связь пользователю (успех/отклонение), логирование.
7. **Тесты и CI**: покрытие критичных сценариев тестами, запуск пайплайна.
8. **Расширения** (optional): отложенные посты, статистика по каналам, интеграция с внешними API для контент-фильтрации.

## Развёртывание
- Докер-образ с `python:3.13-slim`, минимальный base image, multi-stage build.
- Мониторинг доступности (uptime robot), алерты по ошибкам (Telegram notifications).

## Поддержка и эволюция
- Вести changelog (`KEEP A CHANGELOG`), semantic versioning.
- Автоматизировать ротацию deep-link токенов и pruning отклонённых заявок.
- Планировать рефакторинг по мере роста (разделение на микросервисы, если нагрузка увеличится).
- Сбор метрик: количество заявок, конверсия одобрения, активность по каналам.
