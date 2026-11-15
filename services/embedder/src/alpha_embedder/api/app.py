import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Body, Depends, FastAPI

from alpha_embedder.embedding_model import EmbeddingModel, get_embedding_model

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.model = await asyncio.to_thread(get_embedding_model)
    yield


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
async def health() -> dict[str, str]:
    return {
        "status": "ok",
        "device": app.state.model.device,
        "model_version": app.state.model.model_version,
    }
