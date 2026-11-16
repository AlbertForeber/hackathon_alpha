from hackathon_alpha.contracts import Material, SearchRequest, UserRequest
from hackathon_alpha.repository.db.engine import sessionLocal
from hackathon_alpha.repository.material_crud import (
    get_materials_by_ids,
    material_fragment_vector_cosine_search,
    material_vector_cosine_search,
)
from hackathon_alpha.repository.models import UserExpertise
from hackathon_alpha.repository.user_expertise_crud import get_user_expertise_with_hierarchy
from hackathon_alpha.service.client import main_system_client
from hackathon_alpha.utils.expert_person_formulas import boost_penalty_for_expertise
from hackathon_alpha.utils.rrf import calculate_rrf


async def pipeline(req: UserRequest) -> list[tuple[Material, float]]:
    rrf_results = await reciprocal_rank_fusion(req.request)

    async with sessionLocal() as session:
        hierarchy = await get_user_expertise_with_hierarchy(session, req.user_id)

    res = await rerank_materials_for_user(rrf_results, hierarchy)
    return res[:10]


async def reciprocal_rank_fusion(req: SearchRequest) -> list[tuple[Material, float]]:
    query_emb = await main_system_client.create_embedding_query(req.query)

    async with sessionLocal() as session:
        relevant_materials: list[tuple[str, float]] = await material_vector_cosine_search(
            session, query_emb
        )
        relevant_material_fragments: list[
            tuple[str, float]
        ] = await material_fragment_vector_cosine_search(session, query_emb)

        rrf = calculate_rrf(relevant_materials, relevant_material_fragments)
        mats = await get_materials_by_ids(session, [x[0] for x in rrf])

        # Доступность могла измениться после поиска кандидатов; такие ID пропускаем.
        return [(mats[material_id], score) for material_id, score in rrf if material_id in mats]


async def rerank_materials_for_user(
    material_score: list[tuple[Material, float]],
    label_user_expertise: dict[str, dict[str, UserExpertise]],
) -> list[tuple[Material, float]]:
    res = []
    for material, score in material_score:
        complexity = material.complexity_score
        known_tags_expertise = []
        known_topics_expertise = []

        for tag in material.tags:
            tag_id = str(tag.id)

            if tag_id in label_user_expertise["tag"]:
                known_tags_expertise.append(label_user_expertise["tag"][tag_id].expertise_flag)

        for topic in material.topics:
            topic_id = str(topic.id)

            if topic_id in label_user_expertise["topic"]:
                known_topics_expertise.append(
                    label_user_expertise["topic"][topic_id].expertise_flag
                )

        boost_penalty = boost_penalty_for_expertise(
            complexity, known_tags_expertise, known_topics_expertise, lambda_w=0.009
        )
        res.append((material, score + boost_penalty))
    return sorted(res, key=lambda item: item[1], reverse=True)
