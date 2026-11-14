from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from hackathon_alpha.contracts import SourceType
from hackathon_alpha.repository.models import MaterialUpdateLog


async def add_log(session: AsyncSession, source_type: SourceType, n_updated: int):
    """Добавление лога успешного обновления конкретной сущности
    Args:
        session - сессия
        source_type: Вид сущности
        n_updated: Кол-во обновившихся строк
    """
    log = MaterialUpdateLog(source_type=source_type, n_updated=n_updated)

    session.add(log)
    await session.flush()


async def get_last_entity_update(session: AsyncSession, source_type: SourceType) -> datetime:
    """Добавление лога успешного обновления конкретной сущности
    Args:
        session - сессия
        source_type: Вид сущности
    """
    stmt = select(func.max(MaterialUpdateLog.created_at)).where(
        MaterialUpdateLog.source_type == source_type
    )

    result = await session.execute(stmt)

    return result.scalar_one_or_none()
