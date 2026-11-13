from fastapi import FastAPI, Query

from hackathon_alpha.api.test import load_articles

app = FastAPI()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/articles")
async def articles(uuid: str = Query(None)) -> dict:
    res = await load_articles(uuid)

    return res
