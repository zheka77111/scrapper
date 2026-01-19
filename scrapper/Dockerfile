# Multi-stage Dockerfile с uv + cron (ЛОГИ В DOCKER LOGS)
FROM python:3.13-slim AS builder

RUN pip install uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
ENV UV_COMPILE_BYTECODE=1
RUN uv sync --no-dev --locked --no-editable

FROM python:3.13-slim AS runtime

RUN apt-get update && apt-get install -y --no-install-recommends \
    cron \
    && rm -rf /var/lib/apt/lists/*

# Создаем директории
RUN mkdir -p /var/spool/cron/crontabs /var/run

WORKDIR /app

# Копируем venv
COPY --from=builder /app/.venv .venv
ENV PATH="/app/.venv/bin:$PATH"

# Копируем код
COPY .env app.py database_handler.py models.py utils.py logger.py providers.py source_config.yaml README.md ./ 

# ✅ Crontab с логами в stdout/stderr (видно в docker logs)
RUN echo "44 15 * * * cd /app && /app/.venv/bin/python app.py > /proc/1/fd/1 2>/proc/1/fd/2" | crontab -
RUN echo "00 08 * * * cd /app && /app/.venv/bin/python app.py > /proc/1/fd/1 2>/proc/1/fd/2" | crontab -
CMD cron -f
