FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /bin/uv

WORKDIR /app

# PYTHONUNBUFFERED - вывод питона сразу в логи
# PYTHONDONTWRITEBYTECODE=1 - питор не создает .pyc
ENV PYTHONUNBUFFED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/

RUN uv sync --locked --no-dev --no-cache
EXPOSE 8080

CMD ["uvicorn", "hackathon_alpha.api.app:app", "--host", "0.0.0.0", "--port", "8000"]