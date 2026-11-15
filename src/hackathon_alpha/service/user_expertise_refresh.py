import logging

from hackathon_alpha.repository.db.engine import sessionLocal
from hackathon_alpha.repository.user_expertise_crud import (
    get_user_expertise_source,
    replace_user_expertise,
)
from hackathon_alpha.utils.personalization_formulas import (
    expertise_flag,
    expertise_thresholds,
)

logger = logging.getLogger(__name__)


# здесь можно будет менять параметры формул
MIN_SUPPORT = 2
BEGINNER_QUANTILE = 0.33
EXPERT_QUANTILE = 0.67


async def refresh_user_expertise():
    async with sessionLocal() as session:
        async with session.begin():
            source_rows = await get_user_expertise_source(session)

            supported_scores = [
                float(row["expertise_score"])
                for row in source_rows
                if (
                    row["completed_course_count"] >= MIN_SUPPORT
                    and row["expertise_score"] is not None
                )
            ]

            beginner_threshold = None
            expert_threshold = None

            if supported_scores:
                beginner_threshold, expert_threshold = expertise_thresholds(
                    supported_scores,
                    beginner_quantile=BEGINNER_QUANTILE,
                    expert_quantile=EXPERT_QUANTILE,
                )

            can_classify = beginner_threshold is not None and beginner_threshold < expert_threshold

            prepared_rows = []

            for row in source_rows:
                score = row["expertise_score"]
                support = row["completed_course_count"]
                flag = 0

                if can_classify:
                    flag = expertise_flag(
                        expertise_score=(float(score) if score is not None else None),
                        support=support,
                        beginner_threshold=beginner_threshold,
                        expert_threshold=expert_threshold,
                        min_support=MIN_SUPPORT,
                    )
                prepared_rows.append(
                    {
                        "user_id": str(row["user_id"]),
                        "taxonomy_type": row["taxonomy_type"],
                        "taxonomy_id": str(row["taxonomy_id"]),
                        "completed_course_count": int(row["completed_course_count"]),
                        "expertise_score": (float(score) if score is not None else None),
                        "expertise_flag": flag,
                    }
                )
            await replace_user_expertise(
                session,
                prepared_rows,
            )
    summary = {
        "users": len({row["user_id"] for row in prepared_rows}),
        "user_label_profiles": len(prepared_rows),
        "supported_profiles": len(supported_scores),
        "beginner_threshold": beginner_threshold,
        "expert_threshold": expert_threshold,
    }

    logger.info("User expertise refreshed: %s", summary)

    return summary
