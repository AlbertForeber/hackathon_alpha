from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from hackathon_alpha.contracts import ArticleSource

q1 = """
SELECT *
FROM reco.article_source
ORDER BY source_id
LIMIT :batch_size;
"""

q2 = """
SELECT *
FROM reco.article_source
WHERE source_id > :after_id
ORDER BY source_id
LIMIT :batch_size;
"""


async def get_articles_batch(
    session: AsyncSession, after_id: str | None = None, batch_size: int = 50
) -> list[ArticleSource]:

    result = await session.execute(
        text(q1 if after_id is None else q2), {"after_id": after_id, "batch_size": batch_size}
    )

    return [ArticleSource.model_validate(row) for row in result.mappings()]
