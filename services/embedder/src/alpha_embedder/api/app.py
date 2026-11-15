import logging
import sys
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Body, Depends, FastAPI, Request
from pydantic import BaseModel, Field

from alpha_embedder.embedding_model import EmbeddingModel, get_embedding_model
from alpha_embedder.worker import EmbeddingWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

logging.getLogger("alpha_embedder.worker").setLevel(logging.DEBUG)

logger = logging.getLogger(__name__)


class EmbeddingRequest(BaseModel):
    texts: list[str] = Field(min_length=1)
    mode: Literal["query", "document"] = "document"


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker = EmbeddingWorker()

    try:
        await worker.start()
        app.state.worker = worker
        yield
    finally:
        await worker.stop()


app = FastAPI(lifespan=lifespan)


@app.post("/fit_texts")
async def fit_texts(
    model: Annotated[EmbeddingModel, Depends(get_embedding_model)], texts: list[str] = Body()
) -> list[tuple[str, bool]]:
    res = model.prepare_documents(texts)

    logger.info("Processed %d texts during fitting", len(res))
    return res


@app.post("/build_plan")
async def build_plan(
    model: Annotated[EmbeddingModel, Depends(get_embedding_model)], block_texts: list[str] = Body()
) -> list[dict]:

    return model.build_fragment_plan(block_texts)


# то, что я хочу протестить
@app.post("/build_plans")
def build_plans(
    model: Annotated[EmbeddingModel, Depends(get_embedding_model)],
    materials: dict[str, list[str]] = Body(),
) -> dict[str, list[dict]]:

    res = {}
    total_frags = 0

    for material_id, block_texts in materials.items():
        res[material_id] = model.build_fragment_plan(block_texts)
        total_frags += len(block_texts)

    logger.info("Processed %d block texts during plan creating", total_frags)
    return res


@app.get("/health")
async def health(model: Annotated[EmbeddingModel, Depends(get_embedding_model)]) -> dict[str, str]:
    return {
        "status": "ok",
        "device": model.device,
        "model_version": model.model_version,
    }


@app.post("/embeddings")
async def embeddings(body: EmbeddingRequest, request: Request) -> list[list[float]]:
    vectors = await request.app.state.worker.submit(texts=body.texts, mode=body.mode)

    logger.info("Created embeddings for %d texts", len(body.texts))
    return vectors
