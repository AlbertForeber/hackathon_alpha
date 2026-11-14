from datetime import datetime
from uuid import UUID

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession

from hackathon_alpha.const import APP_SCHEMA_NAME, SOURCE_BINDINGS
from hackathon_alpha.contracts import SourceType


async def refresh_entities(source_type: SourceType, session: AsyncSession):
    """Обновление `MATERIALIZED VIEW`

    Args:
        source_type: Тип сущности, в обновлении подставляется автоматически, для ручного вызова есть `SourceTypeEnum`
    """
    await session.execute(
        text(f"REFRESH MATERIALIZED VIEW {APP_SCHEMA_NAME}.{SOURCE_BINDINGS[source_type][0]}")
    )


async def get_entities_batch(
    source_type: SourceType,
    session: AsyncSession,
    last_update_time: datetime | None = None,
    after_id: UUID | None = None,
    batch_size: int = 50,
) -> list[RowMapping]:
    """Универсальный метод батчингого получения сущности

    Args:
        source_type: Тип сущности, в обновлении подставляется автоматически, для ручного вызова есть `SourceTypeEnum`
        session: Сессия БД
        last_update_time: Нижняя граница даты изменения; None отключает фильтр по времени
        after_id: Параметр keyset-pagination - основа батчинга, на каждом шаге подставляем последний обработанный `source_id`
        batch_size: Размер обрабатываемой пачки
    Returns:
        Список строк батча; пустой список означает конец обхода
    """
    if batch_size < 1:
        raise ValueError("batch_size должен быть положительным")

    conditions: list[str] = []
    params: dict[str, object] = {"batch_size": batch_size}

    if after_id is not None:
        conditions.append("source_id > :after_id")
        params["after_id"] = after_id

    if last_update_time is not None:
        conditions.append(
            "(source_created_at > :last_update_time OR source_modified_at > :last_update_time)"
        )
        params["last_update_time"] = last_update_time

    entity_name = SOURCE_BINDINGS[source_type][0]
    query = f"SELECT * FROM {APP_SCHEMA_NAME}.{entity_name}"
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY source_id LIMIT :batch_size"

    result = await session.execute(text(query), params)
    return list(result.mappings())
