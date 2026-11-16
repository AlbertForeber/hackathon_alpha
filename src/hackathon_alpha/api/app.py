import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Query
from fastapi.staticfiles import StaticFiles

from hackathon_alpha.contracts import SearchRequest, UserRequest
from hackathon_alpha.service.client import main_system_client
from hackathon_alpha.service.explanation_label import explanation_label_generation
from hackathon_alpha.service.query import reciprocal_rank_fusion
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
async def search(query: str = Query(None)):
    return await reciprocal_rank_fusion(UserRequest(request=SearchRequest(query=query)))


@app.get("/api/search")
async def frontend_search(query: str = Query(..., min_length=1)):
    ranked = await reciprocal_rank_fusion(UserRequest(request=SearchRequest(query=query)))

    explanations = {
        material.material_id: explanation
        for material, explanation in explanation_label_generation(
            [material for material, score in ranked]
        )
    }

    return {
        "items": [
            {
                "material_id": material.material_id,
                "source_type": material.source_type,
                "title": material.title,
                "description": material.description,
                "url": material.url,
                "duration_minutes": material.duration_minutes,
                "complexity_score": material.complexity_score,
                "topics": [
                    {"id": str(topic.id), "title": topic.title} for topic in material.topics
                ],
                "score": float(score),
                "explanation": explanations[material.material_id],
            }
            for material, score in ranked
        ]
    }


FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"

app.mount(
    "/",
    StaticFiles(directory=FRONTEND_DIR, html=True),
    name="frontend",
)
