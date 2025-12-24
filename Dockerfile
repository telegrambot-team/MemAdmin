# syntax=docker/dockerfile:1.4
FROM python:3.14-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_LINK_MODE=copy

WORKDIR /app

RUN apt-get update \
    && apt-get install --no-install-recommends -y build-essential libpq-dev make \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

COPY pyproject.toml uv.lock README.md ./
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .
COPY config.yaml config.yaml
COPY config.yaml.example config.yaml.example

RUN uv sync --no-dev --frozen --no-editable


FROM python:3.14-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}" \
    MEMADMIN_CONFIG_PATH=/app/config/config.yaml

WORKDIR /app

COPY --from=builder /app/.venv /opt/venv

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .
COPY config.yaml ./config/config.yaml
COPY config.yaml.example ./config/config.yaml.example
COPY config/docker.config.yaml ./config/docker.config.yaml

RUN mkdir -p /app/logs \
    && addgroup --system bot \
    && adduser --system --ingroup bot --home /app bot \
    && chown -R bot:bot /app

USER bot

VOLUME ["/app/config", "/app/logs"]

ENTRYPOINT ["start-bot"]
