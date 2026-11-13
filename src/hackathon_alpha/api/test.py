from hackathon_alpha.repository.crud import get_articles_batch
from hackathon_alpha.repository.db.engine import sessionLocal


async def load_articles(last_id: str | None) -> dict:
    async with sessionLocal() as session:
        articles = await get_articles_batch(session, last_id)

    # Сессия уже закрыта, данные находятся в Pydantic-объектах.

    return {"processed": len(articles), "last_uuid": articles[-1].source_id if articles else None}
