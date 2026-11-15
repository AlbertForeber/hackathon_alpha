from ..contracts import Material
from ..repository.models import UserExpertise
from ..utils.expert_person_formulas import boost_penalty_for_expertise


async def rerank_materials_for_user(
    material_score: list[tuple[Material, float]],
    label_user_expertise: dict[str, dict[str, UserExpertise]],
):
    res = []
    for material, score in material_score:
        complexity = material.complexity_score
        known_tags_expertise = []
        known_topics_expertise = []
        for tag in material.tags:
            tag_id = str(tag.id)
            if tag_id in label_user_expertise["tag"].keys():
                known_tags_expertise.append(label_user_expertise["tag"][tag].expertise_flag)
        for topic in material.topics:
            topic_id = str(topic.id)
            if topic_id in label_user_expertise["topic"].keys():
                known_topics_expertise.append(label_user_expertise["topic"][topic].expertise_flag)
        boost_penalty = boost_penalty_for_expertise(
            complexity, known_tags_expertise, known_topics_expertise
        )
        res.append((material, score + boost_penalty))
    return sorted(res, key=lambda item: item[1], reverse=True)
