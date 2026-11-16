from collections import defaultdict

from sqlalchemy import Boolean, Column, MetaData, String, Table, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from hackathon_alpha.const import APP_SCHEMA_NAME
from hackathon_alpha.contracts import Material, MaterialFragment
from hackathon_alpha.repository.models import MaterialFragmentModel, MaterialModel

# Read-only описание существующего VIEW; в Base.metadata его не добавляем.
material_access = Table(
    "material_access",
    MetaData(),
    Column("material_id", String),
    Column("is_catalog_candidate", Boolean),
    schema=APP_SCHEMA_NAME,
)
catalog_material_ids = select(material_access.c.material_id).where(
    material_access.c.is_catalog_candidate.is_(True)
)

q = """
SELECT material_id, text_hash FROM {table_name}
WHERE material_id = ANY(CAST(:ids AS text[]))
"""

qp = """
SELECT material_id, fragment_order, text_hash FROM {table_name}
WHERE material_id = ANY(CAST(:ids AS text[]))
ORDER BY material_id, fragment_order
"""

q_access = """
SELECT material_id, access_type FROM {table_name}
WHERE material_id = ANY(CAST(:ids AS text[]))
"""


async def get_text_hashes_by_ids(session: AsyncSession, ids: list[str]) -> dict[str, str]:
    """Возвращает хеши найденных материалов по material_id; отсутствующие ID пропускаются."""
    if not ids:
        return {}

    # query = text(q.format(table_name=APP_SCHEME_NAME + ".materials")).bindparams(
    #     bindparam("ids", expanding=True)
    # )
    query = text(q.format(table_name=APP_SCHEMA_NAME + ".material_fragments"))
    result = await session.execute(query, {"ids": ids})

    return {row["material_id"]: row["text_hash"] for row in result.mappings()}


async def get_fragment_text_hashes_by_ids(
    session: AsyncSession, ids: list[str]
) -> dict[str, dict[str, int]]:
    """Возвращает хешни найденных фрагментов по material_id, вывод сортирован по order"""
    if not ids:
        return {}

    query = text(qp.format(table_name=APP_SCHEMA_NAME + ".material_fragments"))
    result = await session.execute(query, {"ids": ids})

    ret = defaultdict(dict)

    for row in result.mappings():
        ret[row["material_id"]][row["fragment_order"]] = row["text_hash"]

    return ret


async def upsert_materials(session: AsyncSession, materials: list[Material]):
    if not materials:
        return

    stmt = insert(MaterialModel).values([m.model_dump(mode="json") for m in materials])

    immutable_columns = {"material_id", "source_type", "source_id"}
    updates = {
        column.name: stmt.excluded[column.name]
        for column in MaterialModel.__table__.columns
        if column.name not in immutable_columns
    }

    stmt = stmt.on_conflict_do_update(index_elements=[MaterialModel.material_id], set_=updates)
    await session.execute(stmt)


async def upsert_material_fragments(
    session: AsyncSession, material_fragments: list[MaterialFragment]
):
    if not material_fragments:
        return

    stmt = insert(MaterialFragmentModel).values(
        [m.model_dump(mode="json") for m in material_fragments]
    )

    immutable_columns = {"material_id", "fragment_order_id"}
    updates = {
        column.name: stmt.excluded[column.name]
        for column in MaterialFragmentModel.__table__.columns
        if column.name not in immutable_columns
    }

    stmt = stmt.on_conflict_do_update(
        index_elements=[MaterialFragmentModel.material_id, MaterialFragmentModel.fragment_order],
        set_=updates,
    )
    await session.execute(stmt)


async def material_vector_cosine_search(
    session: AsyncSession, query: list[float], limit: int = 30
) -> list[tuple[str, float]]:
    stmt = (
        select(
            MaterialModel.material_id,
            MaterialModel.embedding.cosine_distance(query).label("distance"),
        )
        .where(
            MaterialModel.material_id.in_(catalog_material_ids),
            MaterialModel.embedding.is_not(None),
        )
        .order_by("distance")
        .limit(limit)
    )

    result = await session.execute(stmt)
    return [(model, float(distance)) for model, distance in result.all()]


async def material_fragment_vector_cosine_search(
    session: AsyncSession, query: list[float], limit: int = 30
) -> list[tuple[str, float]]:
    stmt = (
        select(
            MaterialFragmentModel.material_id,
            MaterialFragmentModel.embedding.cosine_distance(query).label("distance"),
        )
        .where(
            MaterialFragmentModel.material_id.in_(catalog_material_ids),
            MaterialFragmentModel.embedding.is_not(None),
        )
        .order_by("distance")
        .limit(limit)
    )

    result = await session.execute(stmt)
    return [(model, float(distance)) for model, distance in result.all()]


async def get_materials_by_ids(session: AsyncSession, ids: list[str]) -> dict[str, Material]:
    """Загружает карточки, которые всё ещё доступны в каталоге на момент SELECT."""
    if not ids:
        return {}

    stmt = select(MaterialModel).where(
        MaterialModel.material_id.in_(ids),
        MaterialModel.material_id.in_(catalog_material_ids),
    )

    result = await session.execute(stmt)
    return {
        model.material_id: Material.model_validate(model, from_attributes=True)
        for model in result.scalars().all()
    }


async def get_material_access_types(
    session: AsyncSession, material_ids: list[str]
) -> dict[str, str]:
    """Возвращает типы доступа найденных материалов по material_id."""
    if not material_ids:
        return {}

    query = text(q_access.format(table_name=APP_SCHEMA_NAME + ".material_access"))
    result = await session.execute(query, {"ids": material_ids})

    return {row["material_id"]: row["access_type"] for row in result.mappings()}
