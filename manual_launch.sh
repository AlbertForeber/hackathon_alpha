docker compose up -d --build api database
uv run --project services/embedder --locked --no-dev uvicorn alpha_embedder.api.app:app --host 0.0.0.0 --port 8001