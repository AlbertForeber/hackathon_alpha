## Локальный запуск: API в Docker, эмбеддер на хосте

Все команды выполняются из корня репозитория. Установить зависимости эмбеддера:

```bash
uv sync --project services/embedder --locked --no-dev
```

Запустить эмбеддер в отдельном терминале:

```bash
uv run --project services/embedder --locked --no-dev \
  uvicorn alpha_embedder.api.app:app --host 0.0.0.0 --port 8001
```

При первом запуске сервис скачивает `Qwen/Qwen3-Embedding-0.6B` в
`data/qwen3-embedding-0.6B/base`, затем загружает модель. После успешного скачивания
создаётся файл `.snapshot-complete`: при следующих запусках скачивание пропускается.
Модель использует GPU, если CUDA доступна. Сейчас используется базовая модель без LoRA.
Для подключения адаптера перед запуском задай `ADAPTER_PATH` — путь к его каталогу.
`MODEL_PATH`, `MODEL_REPO_ID` и `MODEL_VERSION` также можно переопределить через окружение.
При смене модели используй отдельный `MODEL_PATH`.

После готовности эмбеддера запустить API и PostgreSQL:

```bash
docker compose up -d --build api database
```

API доступен на `http://localhost:8000`, эмбеддер — на `http://localhost:8001`.
Внутри контейнера API обращается к эмбеддеру по `EMBEDDER_URL`, заданному в Compose:
`http://host.docker.internal:8001`. Имя хоста добавлено через `extra_hosts`.
Сервис `model` в Compose закомментирован; API зависит только от PostgreSQL.
Эмбеддер запускается отдельно и должен работать к моменту обработки материалов.

Проверить оба сервиса и соединение из контейнера:

```bash
curl --fail http://localhost:8000/health
curl --fail http://localhost:8001/health
docker compose exec -T api python -c 'import os, urllib.request; print(urllib.request.urlopen(os.environ["EMBEDDER_URL"] + "/health", timeout=10).read().decode())'
```

`/health` эмбеддера становится доступен после загрузки модели и возвращает устройство
(`cuda` или `cpu`) и версию модели. Если запуск прерван во время скачивания, следующий
запуск повторит `snapshot_download`, который переиспользует уже скачанные файлы.

Остановка API и БД: `docker compose stop`. Эмбеддер останавливается через `Ctrl+C`
в его терминале. Данные PostgreSQL сохраняются в Docker volume `postgres_data`,
веса модели — в локальном каталоге `data/`.

## Качество кода

Установить зависимости разработки и включить проверки перед коммитами:

```bash
uv sync --locked
uv run pre-commit install
```

Запустить проверки для всех отслеживаемых Git файлов:

```bash
uv run pre-commit run --all-files
```

Перед каждым коммитом Ruff проверяет подготовленные к коммиту Python-файлы, исправляет
исправляемые нарушения и форматирует код. Если проверка изменила файл,
просмотри изменения, снова добавь его через `git add` и повтори коммит.

Проверить весь проект без изменения файлов:

```bash
uv run ruff check .
uv run ruff format --check .
```

Исправить нарушения и отформатировать код вручную:

```bash
uv run ruff check --fix .
uv run ruff format .
```
