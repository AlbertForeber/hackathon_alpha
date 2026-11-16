import logging

from hackathon_alpha.contracts import Material, UserRequest
from hackathon_alpha.repository.db.engine import sessionLocal
from hackathon_alpha.repository.material_crud import (
    get_materials_by_ids,
    material_fragment_vector_cosine_search,
    material_vector_cosine_search,
)
from hackathon_alpha.service.client import main_system_client
from hackathon_alpha.utils.rrf import calculate_rrf


async def reciprocal_rank_fusion(req: UserRequest) -> list[tuple[Material, float]]:
    query_emb = await main_system_client.create_embedding_query(req.request.query)

    async with sessionLocal() as session:
        relevant_materials: list[tuple[str, float]] = await material_vector_cosine_search(
            session, query_emb
        )
        relevant_material_fragments: list[
            tuple[str, float]
        ] = await material_fragment_vector_cosine_search(session, query_emb)

        logging.info(
            "Ln mats %d, ln frags %d", len(relevant_materials), len(relevant_material_fragments)
        )

        rrf = calculate_rrf(relevant_materials, relevant_material_fragments)

        logging.info("ln rrf %d", len(rrf))

        mats = await get_materials_by_ids(session, [x[0] for x in rrf])

        logging.info("db ln mats %d", len(mats))

        return [(mats[material_id], score) for material_id, score in rrf]
