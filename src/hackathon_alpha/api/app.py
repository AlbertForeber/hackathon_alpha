import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query

from hackathon_alpha.contracts import SearchRequest, UserRequest
from hackathon_alpha.service.client import main_system_client
from hackathon_alpha.service.query import reciprocal_rank_fusion
from hackathon_alpha.service.refresh import run_refresh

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


@app.get("/entities")
async def entities(uuid: str = Query(None)):
    await run_refresh()


@app.get("/search")
async def search(query: str = Query(None)):
    return await reciprocal_rank_fusion(UserRequest(request=SearchRequest(query=query)))
