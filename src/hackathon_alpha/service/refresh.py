import logging
from hashlib import sha256
from time import perf_counter
from uuid import UUID

from hackathon_alpha.const import SOURCE_BINDINGS, SourceTypeEnum
from hackathon_alpha.contracts import Material, MaterialFragment
from hackathon_alpha.repository.db.engine import sessionLocal
from hackathon_alpha.repository.log_crud import add_log, get_last_entity_update
from hackathon_alpha.repository.material_crud import (
    get_fragment_text_hashes_by_ids,
    get_text_hashes_by_ids,
    update_fragment_metadata,
    update_material_metadata,
    upsert_material_fragments,
    upsert_materials,
)
from hackathon_alpha.repository.source_crud import get_entities_batch, refresh_entities
from hackathon_alpha.service.client import main_system_client
from hackathon_alpha.service.entity_processors import transform_any

logger = logging.getLogger(__name__)


def build_demo_material() -> Material:
    """Создаёт синтетический материал для ручной проверки валидации и UPSERT."""
    source_id = UUID("00000000-0000-4000-8000-000000000001")
    embedding_text = (
        "Тестовый материал: первые клиенты кофейни.\n"
        "Определите целевую аудиторию, подготовьте предложение "
        "и проверьте один канал привлечения клиентов."
    )
    return Material(
        material_id=f"articles:{source_id}",
        source_type="articles",
        source_id=source_id,
        title="Тестовый материал: первые клиенты кофейни",
        description="Синтетический пример для ручного тестирования.",
        quality_flags={"is_synthetic": True},
        embedding_text=embedding_text,
        embedding=None,
        embedding_model=None,
        preparation_version="demo-v1",
        text_hash=sha256(embedding_text.encode("utf-8")).hexdigest(),
    )


def build_demo_material_fragment() -> MaterialFragment:
    """Создаёт тестовый фрагмент материала из build_demo_material()."""
    material = build_demo_material()
    text = "Определите целевую аудиторию кофейни и подготовьте предложение для первых клиентов."
    return MaterialFragment(
        material_id=material.material_id,
        fragment_order=0,
        text=text,
        embedding=None,
        embedding_model=None,
        preparation_version=material.preparation_version,
        text_hash=sha256(text.encode("utf-8")).hexdigest(),
        source_refs=[],
    )


async def run_refresh():
    en_started = perf_counter()
    for source_type in SourceTypeEnum:
        started = perf_counter()
        after_id = None
        n_updated = 0

        async with sessionLocal() as session:
            try:
                await refresh_entities(source_type, session)
                await session.commit()
            except Exception:
                await session.rollback()
                logger.exception(
                    "Failed to refresh view for entity type: %s",
                    source_type,
                )
                continue

        async with sessionLocal() as session:
            while True:
                try:
                    last_update = await get_last_entity_update(session, source_type)
                    entities = await get_entities_batch(source_type, session, last_update, after_id)

                    if not entities:
                        await add_log(session, source_type, n_updated)
                        break

                    source_type_class = SOURCE_BINDINGS[source_type][1]
                    entities = [source_type_class.model_validate(row) for row in entities]

                    ids = [x.material_id for x in entities]
                    materials_hashes = await get_text_hashes_by_ids(session, ids)
                    fragment_material_hashes = await get_fragment_text_hashes_by_ids(session, ids)

                    # TODO удаление материалов надо учесть мне + эмбеддинги
                    (
                        mat_to_emb,
                        mat_to_ups,
                        fraq_to_emb,
                        fraq_to_ups,
                        fraq_to_del,
                    ) = await transform_any(
                        source_type, entities, materials_hashes, fragment_material_hashes
                    )

                    await create_embeddings_for_mats(mat_to_emb, fraq_to_emb)

                    await upsert_materials(session, mat_to_emb)
                    await update_material_metadata(session, mat_to_ups)
                    await upsert_material_fragments(session, fraq_to_emb)
                    await update_fragment_metadata(session, fraq_to_ups)

                    after_id = entities[-1].source_id
                    n_updated += len(entities)

                    process_demo(entities, materials_hashes, fragment_material_hashes, source_type)
                except Exception:
                    await session.rollback()
                    logger.exception(
                        "Failed to process entity type: %s. Last ID: %s",
                        source_type,
                        after_id,
                    )
                    break
            await session.commit()

            elapsed = perf_counter() - started
            logger.info(
                "Total succesfully processed entities '%s': %d. Time elapsed: %.3f seconds",
                source_type,
                n_updated,
                elapsed,
            )

    en_elapsed = perf_counter() - en_started
    logger.info("Refresh job finished. Time elapsed: %.3f seconds", en_elapsed)


async def create_embeddings_for_mats(
    mats: list[Material], mat_frags: list[MaterialFragment], batch_size=50
):

    for s_ind in range(0, len(mats), batch_size):
        batch = mats[s_ind : s_ind + batch_size]
        mat_texts = [mat.embedding_text for mat in batch]

        mat_embds = await main_system_client.create_embeddings_docs(mat_texts)

        for mat, embedding in zip(batch, mat_embds, strict=True):
            mat.embedding = embedding

    for s_ind in range(0, len(mat_frags), batch_size):
        frag_batch = mat_frags[s_ind : s_ind + batch_size]
        mat_frag_texts = [mat_frag.text for mat_frag in frag_batch]

        mat_frag_emds = await main_system_client.create_embeddings_docs(mat_frag_texts)

        for frag, embedding in zip(frag_batch, mat_frag_emds, strict=True):
            frag.embedding = embedding


def process_demo(ent, hashes, frag_hashes, source_type):
    logger.info(
        "Successfully processed batch: %d inserted, %d updated. Entity type: %s",
        len(ent) - len(hashes),
        len(hashes),
        source_type,
    )
