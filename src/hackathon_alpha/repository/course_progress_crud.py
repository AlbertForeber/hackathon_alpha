from sqlalchemy import text

q_course_progress = """
WITH latest_enrollments AS (
    SELECT DISTINCT ON (b."CourseId")
        b."CourseId" AS course_id,
        b."Id" AS course_user_id,
        b."IsCompleted" AS is_completed,
        b."Completed" AS completed_at,
        b."StudyingStartDate" AS started_at,
        b."LessonsCompleted" AS lessons_completed
    FROM public."CourseUserBindings" b
    WHERE b."UserId" = CAST(:user_id AS uuid)
      AND NOT COALESCE(b."IsDeleted", false)
      AND ('courses:' || b."CourseId"::text)
          = ANY(CAST(:ids AS text[]))
    ORDER BY
        b."CourseId",
        b."Created" DESC NULLS LAST,
        b."Modified" DESC NULLS LAST,
        b."Id" DESC
)
SELECT
    'courses:' || e.course_id::text AS material_id,
    (
        NOT e.is_completed
        AND e.completed_at IS NULL
        AND (
            e.started_at IS NOT NULL
            OR COALESCE(e.lessons_completed, 0) > 0
            OR EXISTS (
                SELECT 1
                FROM public."CourseUserLessonBindings" lesson
                WHERE lesson."CourseUserId" = e.course_user_id
                  AND (
                      lesson."StudyingStartDate" IS NOT NULL
                      OR lesson."Completed" IS NOT NULL
                  )
            )
        )
    ) AS is_in_progress
FROM latest_enrollments e
"""


async def get_course_progress(session, user_id, material_ids):
    if not material_ids:
        return {}

    result = await session.execute(
        text(q_course_progress),
        {"user_id": str(user_id), "ids": material_ids},
    )

    return {row["material_id"]: row["is_in_progress"] for row in result.mappings()}
