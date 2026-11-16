from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from hackathon_alpha.repository.models import UserExpertise

USER_EXPERTISE_SOURCE_SQK = """
WITH completed_courses AS (
    SELECT DISTINCT
        bind."UserId" AS user_id,
        'courses:' || bind."CourseId"::text AS material_id
    FROM public."CourseUserBindings" bind
    
    WHERE bind."UserId" IS NOT NULL
        AND NOT COALESCE(bind."IsDeleted", false)
        AND bind."IsCompleted" IS TRUE
),
course_taxonomy AS (
    SELECT DISTINCT
        material.material_id,
        material.complexity_score,
        labels.taxonomy_type,
        CAST(item.value ->> 'id' as uuid) AS taxonomy_id
    
    FROM reco.materials material
    
    CROSS JOIN LATERAL (
        VALUES
            ('topic', material.topics),
            ('tag', material.tags)
    ) AS labels(taxonomy_type, items)
        
    CROSS JOIN LATERAL jsonb_array_elements(
        CASE
            WHEN jsonb_typeof(labels.items) = 'array'
                THEN labels.items
            ELSE '[]' ::jsonb
        END
    ) AS item(value)
    
    WHERE material.source_type = 'courses'
        AND item.value ->> 'id' IS NOT NULL
)
SELECT
    completed.user_id,
    taxonomy.taxonomy_type,
    taxonomy.taxonomy_id,
    
    count(*)::integer
        AS completed_course_count,
    
    avg(taxonomy.complexity_score)
        AS expertise_score
FROM completed_courses completed

JOIN course_taxonomy taxonomy
    ON taxonomy.material_id = completed.material_id

GROUP BY
    completed.user_id,
    taxonomy.taxonomy_type,
    taxonomy.taxonomy_id
"""


async def get_user_expertise_source(session):
    result = await session.execute(text(USER_EXPERTISE_SOURCE_SQK))

    return [dict(row) for row in result.mappings()]


async def replace_user_expertise(session, rows):
    if not rows:
        return

    # statement = text("""INSERT INTO reco.user_taxonomy_expertise (
    #         user_id,
    #         taxonomy_type,
    #         taxonomy_id,
    #         completed_course_count,
    #         expertise_score,
    #         expertise_flag
    #     )
    #     VALUES (
    #         CAST(:user_id AS uuid),
    #         :taxonomy_type,
    #         CAST(:taxonomy_id AS uuid),
    #         :completed_course_count,
    #         :expertise_score,
    #         :expertise_flag
    #     )
    # """)

    immutable_columns = {"user_id", "taxonomy_type", "taxonomy_id"}

    for offset in range(0, len(rows), 1000):
        stmt = insert(UserExpertise).values(rows[offset : offset + 1000])
        updates = {
            column.name: stmt.excluded[column.name]
            for column in UserExpertise.__table__.columns
            if column.name not in immutable_columns
        }

        stmt = stmt.on_conflict_do_update(
            index_elements=[
                UserExpertise.user_id,
                UserExpertise.taxonomy_type,
                UserExpertise.taxonomy_id,
            ],
            set_=updates,
        )

        await session.execute(stmt)


async def get_user_expertise_with_hierarchy(
    session: AsyncSession, user_id: UUID
) -> dict[str, dict[str, UserExpertise]]:
    hierarchy = {"tag": dict(), "topic": dict()}

    stmt = select(UserExpertise).where(UserExpertise.user_id == user_id)

    results = (await session.execute(stmt)).scalars().all()

    for i in results:
        hierarchy[i.taxonomy_type][str(i.taxonomy_id)] = i

    return hierarchy


async def get_demo_users(session: AsyncSession, limit: int = 1000) -> list[dict]:
    result = await session.execute(
        text("""
            WITH completed AS (
                SELECT "UserId" AS user_id,
                       count(DISTINCT "CourseId")::integer AS completed_course_count
                FROM public."CourseUserBindings"
                WHERE "UserId" IS NOT NULL
                    AND NOT COALESCE("IsDeleted", false)
                    AND "IsCompleted" IS TRUE
                GROUP BY "UserId"
            ), expertise AS (
                SELECT user_id, count(*)::integer AS profile_count,
                       count(*) FILTER (WHERE expertise_flag = -1)::integer AS beginner_count,
                       count(*) FILTER (WHERE expertise_flag = 1)::integer AS expert_count
                FROM reco.user_taxonomy_expertise
                GROUP BY user_id
            )
            SELECT COALESCE(expertise.user_id, completed.user_id) AS user_id,
                   COALESCE(completed_course_count, 0) AS completed_course_count,
                   COALESCE(profile_count, 0) AS profile_count,
                   COALESCE(beginner_count, 0) AS beginner_count,
                   COALESCE(expert_count, 0) AS expert_count
            FROM completed
            FULL OUTER JOIN expertise USING (user_id)
            ORDER BY profile_count DESC, completed_course_count DESC, user_id
            LIMIT :limit
        """),
        {"limit": limit},
    )
    return [{**row, "user_id": str(row["user_id"])} for row in result.mappings()]
