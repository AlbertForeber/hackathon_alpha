from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from hackathon_alpha.contracts import OnboardingExpertiseRequest
from hackathon_alpha.repository.user_expertise_crud import (
    get_onboarding_topics,
    save_onboarding_expertise,
)

LEVEL_FLAGS = {"beginner": -1, "intermediate": 0, "advanced": 1}


class UnknownOnboardingTopics(ValueError):
    pass


async def save_user_onboarding(
    session: AsyncSession, user_id: UUID, answers: OnboardingExpertiseRequest
) -> dict:
    topics = await get_onboarding_topics(session)
    available = {UUID(topic["id"]) for topic in topics}
    topic_ids = list(dict.fromkeys(answers.topic_ids))
    if not set(topic_ids).issubset(available):
        raise UnknownOnboardingTopics("Выберите темы из актуального списка в анкете.")

    flag = LEVEL_FLAGS[answers.level]
    await save_onboarding_expertise(session, user_id, topic_ids, flag)
    return {
        "user_id": str(user_id),
        "topic_ids": [str(topic_id) for topic_id in topic_ids],
        "expertise_flag": flag,
    }
