# Докеризация проекта
ОЧЕНЬ ВАЖНО:
СПРАШИВАЙ ВОПРОСЫ, там где не понятно

## Подзадачи
- [x] Добавить двухфазный докерфайл для запуска бота, пример:
```
# syntax=docker/dockerfile:1.4
FROM python:3.14-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    VENV_PATH=/opt/venv

WORKDIR /app

RUN apt-get update \
    && apt-get install --no-install-recommends -y make \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

COPY Makefile pyproject.toml README.md ./
COPY src ./src

RUN make setup VENV="${VENV_PATH}" INSTALL_EXTRAS= INSTALL_EDITABLE=0


FROM python:3.14-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}" \
    GROUP_INVITER_CONFIG=/app/config/config.yaml

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY config ./config

RUN mkdir -p /app/logs \
    && addgroup --system bot \
    && adduser --system --ingroup bot --home /app bot \
    && chown -R bot:bot /app

USER bot

VOLUME ["/app/logs"]

ENTRYPOINT ["start-bot"]
```
- [x] Создать `docker-compose.yml` для запуска бота, postgres базы и Redis
- [x] Настроить FSM хранилище `aiogram` и rate limiting для использования redis.
- [x] Реализовать утилиты для работы с deep-link токенами и кэшами.

## Критерии приёмки
- При локальном запуске Redis доступен и бот успешно подключается (проверено логами/тестом).
- FSM состояния сохраняются в Redis и восстанавливаются после перезапуска бота.
- Deep-link токены ограничиваются по времени жизни и количеству использований.
