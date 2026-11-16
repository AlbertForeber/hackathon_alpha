import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from hackathon_alpha.contracts import OnboardingExpertiseRequest, SearchRequest, UserRequest
from hackathon_alpha.repository.db.engine import sessionLocal
from hackathon_alpha.repository.user_expertise_crud import get_demo_users, get_onboarding_topics
from hackathon_alpha.service.client import main_system_client
from hackathon_alpha.service.course_progress import load_course_progress
from hackathon_alpha.service.explanation_label import explanation_label_generation
from hackathon_alpha.service.onboarding import UnknownOnboardingTopics, save_user_onboarding
from hackathon_alpha.service.material_access import load_material_access_types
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
logger = logging.getLogger(__name__)

SearchQuery = Annotated[str, Query(min_length=1, max_length=300, pattern=r"\S")]


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        await main_system_client.close()


app = FastAPI(lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    fields = []
    for error in exc.errors():
        field = str(error["loc"][1] if len(error["loc"]) > 1 else error["loc"][0])
        if field in {"user_id", "uuid"}:
            message = "Выберите пользователя или укажите корректный UUID."
        elif field == "query":
            message = (
                "Запрос должен быть не длиннее 300 символов."
                if error["type"] == "string_too_long"
                else "Введите непустой поисковый запрос."
            )
        elif field == "topic_ids":
            message = "Выберите хотя бы одну тему из списка в анкете."
        elif field == "level":
            message = "Выберите уровень знаний: начальный, средний или продвинутый."
        else:
            message = "Некорректное значение параметра."
        fields.append({"field": field, "message": message})
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Проверьте параметры запроса.",
                "fields": fields,
            }
        },
    )


@app.exception_handler(httpx.HTTPError)
async def upstream_error_handler(request: Request, exc: httpx.HTTPError):
    if isinstance(exc, httpx.TimeoutException):
        status, code = 504, "embedder_timeout"
        message = "Сервис обработки запроса не успел ответить. Попробуйте ещё раз позже."
    elif isinstance(exc, httpx.RequestError):
        status, code = 503, "embedder_unavailable"
        message = "Сервис обработки запроса временно недоступен. Попробуйте позже."
    elif isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {429, 503}:
        status, code = 503, "embedder_busy"
        message = "Сервис обработки запроса занят. Попробуйте ещё раз позже."
    else:
        status, code = 502, "embedder_error"
        message = "Сервис обработки запроса вернул ошибку. Попробуйте позже."
    logger.warning("Ошибка внешнего сервиса при обработке %s: %s", request.url.path, exc)
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.exception_handler(Exception)
async def internal_error_handler(request: Request, exc: Exception):
    logger.exception("Ошибка при обработке %s", request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "Не удалось выполнить запрос. Попробуйте ещё раз позже.",
            }
        },
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/refresh")
async def refresh():
    await run_refresh()


@app.get("/refresh_user")
async def refresh_user():
    await refresh_user_expertise()


@app.get("/search")
async def search(query: SearchQuery, uuid: UUID = Query(...)):
    ranked = await pipeline(UserRequest(request=SearchRequest(query=query.strip()), user_id=uuid))
    return [material for material, _score in ranked]


@app.get("/api/users")
async def frontend_users(limit: int = Query(1000, ge=1, le=1000)):
    """Профили для переключения в демо, включая пользователей с историей курсов."""
    async with sessionLocal() as session:
        users = await get_demo_users(session, limit=limit)
    return {"items": users}


@app.get("/api/onboarding/topics")
async def onboarding_topics():
    async with sessionLocal() as session:
        topics = await get_onboarding_topics(session)
    return {"items": topics}


@app.put("/api/users/{user_id}/expertise")
async def save_onboarding(user_id: UUID, answers: OnboardingExpertiseRequest):
    try:
        async with sessionLocal.begin() as session:
            result = await save_user_onboarding(session, user_id, answers)
    except UnknownOnboardingTopics as exc:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": str(exc),
                    "fields": [{"field": "topic_ids", "message": str(exc)}],
                }
            },
        )
    return result


@app.get("/api/search")
async def frontend_search(query: SearchQuery, user_id: UUID = Query(...)):
    ranked = await pipeline(
        UserRequest(request=SearchRequest(query=query.strip()), user_id=user_id)
    )

    course_progress = await load_course_progress(
        user_id,
        [material.material_id for material, _ in ranked],
    )

    access_types = await load_material_access_types(
        [material.material_id for material, _ in ranked]
    )

    explanations = {
        material.material_id: explanation
        for material, explanation in explanation_label_generation(
            [material for material, score in ranked]
        )
    }

    return {
        "user_id": str(user_id),
        "items": [
            {
                "material_id": material.material_id,
                "source_type": material.source_type,
                "title": material.title,
                "description": material.description,
                "url": material.url,
                "duration_minutes": material.duration_minutes,
                "complexity_score": material.complexity_score,
                "access_type": access_types.get(material.material_id),
                "topics": [
                    {"id": str(topic.id), "title": topic.title} for topic in material.topics
                ],
                "score": float(score),
                "explanation": explanations[material.material_id],
                "is_in_progress": course_progress.get(material.material_id, False),
            }
            for material, score in ranked
        ],
    }


FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"

app.mount(
    "/",
    StaticFiles(directory=FRONTEND_DIR, html=True),
    name="frontend",
)
