import logging
import sys
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, Query

from hackathon_alpha.contracts import SearchRequest, UserRequest
from hackathon_alpha.service.client import main_system_client
from hackathon_alpha.service.query import pipeline
from hackathon_alpha.service.refresh import run_refresh
from hackathon_alpha.service.user_expertise_refresh import refresh_user_expertise

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: client is ready
    yield
    # Graceful shutdown
    await main_system_client.close()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/refresh")
async def refresh():
    await run_refresh()


@app.get("/search")
async def search(query: str = Query(None), uuid: UUID = Query(None)):
    return await pipeline(UserRequest(request=SearchRequest(query=query), user_id=uuid))


@app.get("/refresh_users")
async def refresh_users():
    await refresh_user_expertise()
