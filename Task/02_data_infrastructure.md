# Инфраструктура данных

## Подзадачи
- [x] Определить SQLAlchemy модели для `users`, `channels`, `channel_admins`, `deep_links`, `submissions`, `audit_logs`.
- [x] Настроить асинхронную сессию в `app/db/session.py` c поддержкой Unit of Work.
- [x] Создать стартовые миграции Alembic.
- [x] Реализовать репозитории и DTO/схемы для сервисного слоя.

## Инфо

### Основные таблицы
| Таблица | Назначение | Ключевые поля |
| --- | --- | --- |
| `users` | Авторизованные пользователи бота | `id`, `tg_id`, `username`, `first_name`, `is_admin` |
| `channels` | Управляемые каналы | `id`, `tg_channel_id`, `title`, `owner_user_id`, `invite_link`, `status` |
| `channel_admins` | Администраторы каналов (могут модерировать) | `id`, `channel_id`, `user_id`, `role` |
| `deep_links` | Аргументы `/start`, привязанные к каналу | `id`, `channel_id`, `token`, `expires_at`, `usage_limit` |
| `submissions` | Поступивший контент | `id`, `channel_id`, `submitted_by_user_id`, `media_type`, `file_id`, `caption`, `status`, `created_at`, `moderated_at`, `moderated_by` |
| `audit_logs` | История действий (регистрация, модерация) | `id`, `entity`, `action`, `payload`, `created_at` |


Таблицы должны отражать типы, используемые в aiogram для соответствующих данных.

Для тестов следуют использовать `testcontainers[postgres]`.

## Критерии приёмки
- Миграции применяются командой `alembic upgrade head` на чистой базе без ошибок.
- Unit тесты репозиториев подтверждают CRUD-операции для основных сущностей.
- Модели покрыты аннотациями типов и соответствуют схеме данных из README.
- Конфигурация базы задаётся в `config.yaml` (секция `database.url`).
