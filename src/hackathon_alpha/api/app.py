import logging
import sys

from fastapi import FastAPI, Query

from hackathon_alpha.service.refresh import run_refresh

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

app = FastAPI()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/entities")
async def entities(uuid: str = Query(None)):
    await run_refresh()
