FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /bin/uv

WORKDIR /app

# PYTHONUNBUFFERED - вывод питона сразу в логи
# PYTHONDONTWRITEBYTECODE=1 - питор не создает .pyc
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

# Этот слой меняется только при изменении зависимостей или настроек проекта.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache --no-install-project

COPY README.md ./
COPY src/ ./src/
COPY frontend/ ./frontend/

# Зависимости уже установлены; теперь устанавливаем сам пакет приложения.
RUN uv sync --locked --no-dev --no-cache
EXPOSE 8000

CMD ["uvicorn", "hackathon_alpha.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
