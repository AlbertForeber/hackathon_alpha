-- PostgreSQL 15+. Requires duration_to_seconds(text).
-- Three views: curriculum, person al progress, and one public-card source row.

CREATE OR REPLACE VIEW reco.course_curriculum_source
WITH (security_invoker = true) AS
WITH RECURSIVE base AS (
    SELECT b."CourseId" AS course_id, b."Id" AS binding_id,
           l."Id" AS lesson_id, b."ParentGroupId" AS parent_group_id,
           coalesce(nullif(btrim(b."Title"), ''), l."Title"::text) AS title,
           nullif(btrim(l."Description"), '') AS description,
           l."IsGroup" AS is_group, l."TypeId" AS lesson_type_id,
           lt."Title"::text AS lesson_type_title,
           l."Duration"::text AS duration_raw,
           reco.duration_to_seconds(l."Duration") AS duration_seconds,
           b."IsTrial" AS is_trial, b."IsClosed" AS is_closed,
           b."ClosedUntil" AS closed_until, b."Order" AS sort_order,
           coalesce(lpad((b."Order"::bigint + 2147483648)::text, 10, '0'),
                    '9999999999') || ':' || l."Id"::text AS sort_key
    FROM public."CourseLessonBindings" b
    JOIN public."Lessons" l ON l."Id" = b."LessonId"
    LEFT JOIN public."LessonTypes" lt ON lt."Id" = l."TypeId"
    WHERE NOT b."IsDeleted" AND NOT l."IsDeleted"
), nodes AS (
    SELECT b.*,
           (b.parent_group_id IS NOT NULL AND NOT EXISTS (
               SELECT 1 FROM base p WHERE p.course_id = b.course_id
                                    AND p.lesson_id = b.parent_group_id
           )) AS parent_missing,
           EXISTS (
               SELECT 1 FROM base p WHERE p.course_id = b.course_id
                                    AND p.lesson_id = b.parent_group_id
                                    AND NOT p.is_group
           ) AS parent_not_group
    FROM base b
), tree AS (
    SELECT n.*, 0 AS depth, ARRAY[n.lesson_id] AS lesson_path,
           ARRAY[n.sort_key] AS sort_path
    FROM nodes n WHERE n.parent_group_id IS NULL OR n.parent_missing
    UNION ALL
    SELECT n.*, p.depth + 1, p.lesson_path || n.lesson_id,
           p.sort_path || n.sort_key
    FROM nodes n
    JOIN tree p ON p.course_id = n.course_id AND p.lesson_id = n.parent_group_id
    WHERE NOT n.lesson_id = ANY(p.lesson_path)
), ordered AS (
    SELECT t.*, false AS hierarchy_unreachable FROM tree t
    UNION ALL
    -- Preserve rootless/cyclic components as flagged nodes; never loop forever.
    SELECT n.*, NULL::integer, ARRAY[n.lesson_id], ARRAY[n.sort_key], true
    FROM nodes n
    WHERE NOT EXISTS (SELECT 1 FROM tree t WHERE t.binding_id = n.binding_id)
), lesson_content AS (
    -- Aggregate AFTER the hierarchy. Do not carry lesson bodies through
    -- recursion or join individual blocks directly to curriculum nodes.
    SELECT e."LessonId" AS content_lesson_id,
           jsonb_agg(jsonb_build_object(
               'block_id', 'LessonEmbedItems:' || e."Id"::text,
               'kind', 'embed_item',
               'type_raw', e."Type",
               'html', nullif(btrim(e."HtmlContent"), ''),
               'params_raw', e."Params"::text,
               'sort_order', e."Order",
               'source_refs', jsonb_build_array(jsonb_build_object(
                   'table', 'LessonEmbedItems', 'id', e."Id",
                   'fields', jsonb_build_array('HtmlContent', 'Params')
               ))
           ) ORDER BY e."Order" NULLS LAST, e."Id") AS content_blocks
    FROM public."LessonEmbedItems" e
    GROUP BY e."LessonId"
)
SELECT course_id, binding_id, lesson_id, parent_group_id, title, description,
       is_group, lesson_type_id, lesson_type_title, duration_raw, duration_seconds,
       is_trial, is_closed, closed_until, sort_order, depth, lesson_path, sort_path,
       parent_missing, parent_not_group, hierarchy_unreachable,
       coalesce(content.content_blocks, '[]'::jsonb) AS content_blocks
FROM ordered
LEFT JOIN lesson_content content ON content.content_lesson_id = ordered.lesson_id;

CREATE OR REPLACE VIEW reco.course_user_progress
WITH (security_invoker = true) AS
WITH enrollments AS (
    SELECT * FROM public."CourseUserBindings" WHERE NOT "IsDeleted"
), curriculum_counts AS (
    SELECT course_id, count(*) FILTER (WHERE NOT is_group) AS lesson_count
    FROM reco.course_curriculum_source GROUP BY course_id
), lesson_progress AS (
    SELECT p."CourseUserId" AS course_user_id,
           count(*) AS activity_rows,
           count(DISTINCT p."LessonId") FILTER (WHERE p."Completed" IS NOT NULL) AS completed_observed,
           count(DISTINCT p."LessonId") FILTER (
               WHERE p."Completed" IS NOT NULL AND n.lesson_id IS NOT NULL
           ) AS completed_current,
           count(*) FILTER (WHERE n.lesson_id IS NULL) AS outside_curriculum,
           count(*) - count(DISTINCT p."LessonId") AS duplicate_rows,
           count(*) FILTER (WHERE p."Completed" < p."Created") AS time_conflicts,
           max(p."Completed") AS latest_completed_at,
           jsonb_agg(jsonb_build_object(
               'lesson_id', p."LessonId", 'completed_at', p."Completed",
               'started_at', p."StudyingStartDate", 'record_created_at', p."Created",
               'in_current_curriculum', n.lesson_id IS NOT NULL
           ) ORDER BY p."LessonId", p."Id") AS items
    FROM public."CourseUserLessonBindings" p
    JOIN enrollments e ON e."Id" = p."CourseUserId"
    LEFT JOIN reco.course_curriculum_source n
      ON n.course_id = e."CourseId" AND n.lesson_id = p."LessonId" AND NOT n.is_group
    GROUP BY p."CourseUserId"
)
SELECT e."Id" AS course_user_id, e."UserId" AS user_id,
       e."CourseId" AS course_id, 'courses:' || e."CourseId"::text AS material_id,
       e."StreamId" AS stream_id, e."Created" AS enrollment_created_at,
       e."StudyingStartDate" AS studying_started_at, e."Completed" AS completed_at,
       e."IsCompleted" AS is_completed, e."Status" AS status_raw,
       e."ContentAccess" AS content_access_raw, e."IsPaid" AS is_paid_raw,
       e."SubscriptionId" AS subscription_id_raw, e."BuyingDate" AS buying_date,
       e."LessonsCompleted" AS saved_lessons_completed,
       coalesce(p.completed_observed, 0) AS observed_completed_lessons,
       coalesce(p.completed_current, 0) AS completed_current_lessons,
       coalesce(c.lesson_count, 0) AS current_lessons_count,
       coalesce(p.completed_current, 0)::numeric / nullif(c.lesson_count, 0) AS progress_fraction,
       coalesce(p.activity_rows, 0) AS lesson_activity_rows_count,
       p.latest_completed_at AS latest_lesson_completed_at,
       coalesce(p.items, '[]'::jsonb) AS lesson_progress,
       jsonb_build_object(
           'saved_lesson_count_mismatch', e."LessonsCompleted" <> coalesce(p.completed_observed, 0),
           'course_completion_conflict', e."IsCompleted" <> (e."Completed" IS NOT NULL),
           'completion_before_enrollment', coalesce(e."Completed" < e."Created", false),
           'lesson_time_conflicts', coalesce(p.time_conflicts, 0) > 0,
           'outside_current_curriculum', coalesce(p.outside_curriculum, 0) > 0,
           'duplicate_lesson_activity', coalesce(p.duplicate_rows, 0) > 0
       ) AS quality_flags
FROM enrollments e
LEFT JOIN curriculum_counts c ON c.course_id = e."CourseId"
LEFT JOIN lesson_progress p ON p.course_user_id = e."Id";

CREATE MATERIALIZED VIEW IF NOT EXISTS reco.course_source AS

WITH taxonomy AS (
    SELECT l."ContentSettingsId" AS settings_id, 'topic'::text AS kind,
           t."Id" AS id, t."Title" AS title, l."Order" AS sort_order
    FROM public."ContentSettingsTopics" l JOIN public."Topics" t ON t."Id" = l."TopicId"
    WHERE NOT t."IsDeleted"
    UNION ALL
    SELECT l."ContentSettingsId", 'tag', t."Id", t."Title", l."Order"
    FROM public."ContentSettingsTags" l JOIN public."Tags" t ON t."Id" = l."TagId"
    WHERE NOT t."IsDeleted"
    UNION ALL
    SELECT l."ContentSettingsId",
           CASE WHEN lower(clean.title) IN ('с опытом', 'без опыта')
                THEN 'audience' ELSE 'industry' END,
           t."Id", clean.title, l."Order"
    FROM public."ContentSettingsIndustries" l
    JOIN public."Industries" t ON t."Id" = l."IndustryId"
    CROSS JOIN LATERAL (
        SELECT btrim(regexp_replace(
            regexp_replace(
                regexp_replace(
                    translate(t."Title"::text, chr(160) || chr(8239), '  '),
                    U&'[0-9#*]\FE0F?\20E3', '', 'g'
                ),
                U&'[\+01F000-\+01FAFF\2600-\27BF\231A-\231B\23E9-\23F3\23F8-\23FA\24C2\25AA-\25AB\25B6\25C0\25FB-\25FE\2934-\2935\2B05-\2B07\2B1B-\2B1C\2B50\2B55\3030\303D\3297\3299\00A9\00AE\203C\2049\2122\2139\FE0E\FE0F\200D\+0E0020-\+0E007F]',
                '', 'g'
            ), '[[:space:]]+', ' ', 'g'
        )) AS title
    ) clean
    WHERE NOT t."IsDeleted"
), activity AS (
    SELECT course_id, count(*) AS enrollments, count(DISTINCT user_id) AS learners,
           count(*) FILTER (WHERE is_completed) AS completed_enrollments,
           count(*) FILTER (WHERE lesson_activity_rows_count > 0) AS with_lesson_activity,
           count(*) FILTER (WHERE (quality_flags->>'saved_lesson_count_mismatch')::boolean) AS counter_mismatches
    FROM reco.course_user_progress GROUP BY course_id
), lesson_membership AS (
    SELECT lesson_id, count(DISTINCT course_id) AS course_count
    FROM reco.course_curriculum_source WHERE NOT is_group GROUP BY lesson_id
), lesson_ratings AS (
    -- In UserRatings the 8b440... discriminator actually identifies Lessons.
    -- Attribute only lessons belonging to exactly one active course curriculum.
    SELECT n.course_id, avg(r."Value"::numeric) AS rating_avg, count(*) AS rating_count
    FROM reco.course_curriculum_source n
    JOIN lesson_membership m ON m.lesson_id = n.lesson_id AND m.course_count = 1
    JOIN public."UserRatings" r ON r."EntityId" = n.lesson_id
    WHERE NOT n.is_group AND NOT r."IsDeleted" AND r."Value" BETWEEN 1 AND 5
      AND r."EntityTypeId" = '8b440b1a-00c3-423a-9bae-3376475eb203'::uuid
    GROUP BY n.course_id
)
SELECT 'courses:' || c."Id"::text AS material_id,
       'courses'::text AS source_type, c."Id" AS source_id, c."Title"::text AS title,
       nullif(btrim(c."Description"), '') AS description,
       info.audience_text AS target_audience_text, info.outcomes_text AS target_text,
       coalesce(meta.topics, '[]'::jsonb) AS topics,
       coalesce(meta.tags, '[]'::jsonb) AS tags,
       coalesce(meta.industry_labels, '[]'::jsonb) AS industry_labels,
       coalesce(meta.audience_labels, '[]'::jsonb) AS audience_labels,
       ceil(reco.duration_to_seconds(c."Duration") / 60.0)::integer AS duration_minutes,
       nullif(btrim(c."Url"), '') AS url,
       coalesce(authors.items, '[]'::jsonb) AS authors,
       coalesce(programme.items, '[]'::jsonb) AS outline,
       coalesce(related.items, '[]'::jsonb) AS related_materials,
       jsonb_build_object(
           'missing_author', authors.ref_count = 0,
           'missing_content_blocks', programme.lesson_count = 0,
           'lesson_count_mismatch', c."LessonQuantity" <> programme.lesson_count,
           'hierarchy_problem', coalesce(programme.hierarchy_problem, false)
       ) AS quality_flags,
       nullif(btrim(c."DescriptionAdditional"), '') AS description_additional,
       nullif(btrim(c."Target"), '') AS target_raw,
       nullif(btrim(c."TitleTag"), '') AS title_tag,
       nullif(btrim(c."DescriptionTag"), '') AS description_tag,
       nullif(btrim(c."TitleNavigation"), '') AS navigation_title,
       nullif(btrim(c."ImageUrl"), '') AS image_path,
       c."Duration" AS duration_raw, reco.duration_to_seconds(c."Duration") AS duration_seconds,
       c."Published" AS published_at, c."Created" AS source_created_at,
       c."Modified" AS source_modified_at,
       settings."Id" AS content_settings_id, coalesce(settings.settings_count, 0) AS content_settings_count,
       c."LessonQuantity" AS declared_lesson_count,
       programme.lesson_count AS current_lesson_count, programme.node_count AS curriculum_nodes_count,
       coalesce(info.items, '[]'::jsonb) AS course_info,
       coalesce(questions.items, '[]'::jsonb) AS faq,
       jsonb_build_object(
           'enrollments_count', coalesce(a.enrollments, 0),
           'learners_count', coalesce(a.learners, 0),
           'completed_enrollments_count', coalesce(a.completed_enrollments, 0),
           'enrollments_with_lesson_activity', coalesce(a.with_lesson_activity, 0),
           'completed_enrollments_share', a.completed_enrollments::numeric / nullif(a.enrollments, 0),
           'saved_progress_mismatches_count', coalesce(a.counter_mismatches, 0)
       ) AS activity_stats,
       c."Rating" AS rating_source,
       NULL::numeric AS rating_votes_avg, NULL::bigint AS rating_votes_count,
       lr.rating_avg AS lesson_rating_avg,
       coalesce(lr.rating_count, 0::bigint) AS lesson_rating_votes_count
FROM public."Courses" c
LEFT JOIN activity a ON a.course_id = c."Id"
LEFT JOIN lesson_ratings lr ON lr.course_id = c."Id"
LEFT JOIN LATERAL (
    SELECT s."Id", count(*) OVER () AS settings_count
    FROM public."ContentSettings" s WHERE s."EntityId" = c."Id"
      AND s."EntityTypeId" = '8b440b1a-00c3-423a-9bae-3376475eb203'::uuid
    ORDER BY s."Modified" DESC NULLS LAST, s."Created" DESC NULLS LAST, s."Id" LIMIT 1
) settings ON true
LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object('id',t.id,'title',t.title,'sort_order',t.sort_order)
                    ORDER BY t.sort_order NULLS LAST,t.id) FILTER (WHERE kind='topic') AS topics,
           jsonb_agg(jsonb_build_object('id',t.id,'title',t.title,'sort_order',t.sort_order)
                    ORDER BY t.sort_order NULLS LAST,t.id) FILTER (WHERE kind='tag') AS tags,
           jsonb_agg(jsonb_build_object('id',t.id,'title',t.title,'sort_order',t.sort_order)
                    ORDER BY t.sort_order NULLS LAST,t.id) FILTER (WHERE kind='industry') AS industry_labels,
        jsonb_agg(
            jsonb_build_object('id', t.id, 'title', t.title, 'sort_order', t.sort_order)
            ORDER BY t.sort_order NULLS LAST, t.id
        ) FILTER (WHERE t.kind = 'audience') AS audience_labels
    FROM taxonomy t WHERE t.settings_id = settings."Id"
) meta ON true
LEFT JOIN LATERAL (
    SELECT count(*) AS ref_count,
           jsonb_agg(jsonb_build_object(
               'author_id',a."Id",'title',nullif(btrim(a."Title"),''),
               'description',nullif(btrim(a."Description"),''),
               'description_ext',nullif(btrim(a."DescriptionExt"),''),
               'url_slug',a."Url",'image_path',a."ImageUrl",'sort_order',b."Order",
               'ref_sources',jsonb_build_array('CourseAuthorBindings'),
               'is_placeholder',coalesce(btrim(a."Title") ~* '^Автор материала [0-9]+$',false)
           ) ORDER BY b."Order" NULLS LAST,b."AuthorId")
           FILTER (WHERE a."Id" IS NOT NULL AND NOT a."IsDeleted") AS items
    FROM public."CourseAuthorBindings" b LEFT JOIN public."Authors" a ON a."Id"=b."AuthorId"
    WHERE b."CourseId"=c."Id"
) authors ON true
LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object(
               'block_id','CourseLessonBindings:'||n.binding_id::text,'kind','course_outline_node',
               'binding_id',n.binding_id,'lesson_id',n.lesson_id,'parent_group_id',n.parent_group_id,
               'title',n.title,'text',n.description,'is_group',n.is_group,'depth',n.depth,
               'sort_order',n.sort_order,'lesson_type_id',n.lesson_type_id,'lesson_type_title',n.lesson_type_title,
               'duration_raw',n.duration_raw,'duration_seconds',n.duration_seconds,
               'is_trial',n.is_trial,'is_closed',n.is_closed,'closed_until',n.closed_until,
               'content_blocks',n.content_blocks,
               'parent_missing',n.parent_missing,'parent_not_group',n.parent_not_group,
               'hierarchy_unreachable',n.hierarchy_unreachable,
               'source_refs',jsonb_build_array(
                   jsonb_build_object('table','Lessons','id',n.lesson_id,'fields',jsonb_build_array('Title','Description')),
                   jsonb_build_object('table','CourseLessonBindings','id',n.binding_id,'fields',jsonb_build_array('Title','ParentGroupId','Order'))
               )
           ) ORDER BY n.sort_path) AS items,
           count(*) AS node_count, count(*) FILTER (WHERE NOT n.is_group) AS lesson_count,
           bool_or(n.parent_missing OR n.parent_not_group OR n.hierarchy_unreachable) AS hierarchy_problem
    FROM reco.course_curriculum_source n WHERE n.course_id=c."Id"
) programme ON true
LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object(
               'info_id',b."Id",'info_type_id',b."CourseInfoTypeId",'info_type',t."Title",
               'title',b."Title",'text',b."Description",'sort_order',b."Order",
               'is_main',b."IsMain",'tariff_id',b."CourseTariffId"
           ) ORDER BY b."CourseInfoTypeId",b."Order" NULLS LAST,b."Id") AS items,
           string_agg(concat_ws(E'\n',nullif(btrim(b."Title"),''),nullif(btrim(b."Description"),'')),
                      E'\n\n' ORDER BY b."Order" NULLS LAST,b."Id") FILTER (
               WHERE b."CourseInfoTypeId"='fafb8d36-dbc9-48ab-9e04-fd0266cd1d18'::uuid AND b."CourseTariffId" IS NULL
           ) AS audience_text,
           string_agg(concat_ws(E'\n',nullif(btrim(b."Title"),''),nullif(btrim(b."Description"),'')),
                      E'\n\n' ORDER BY b."Order" NULLS LAST,b."Id") FILTER (
               WHERE b."CourseInfoTypeId"='fbf98d7f-0bc7-4195-be27-be3129378a61'::uuid AND b."CourseTariffId" IS NULL
           ) AS outcomes_text
    FROM public."CourseInfoBindings" b JOIN public."CourseInfoTypes" t ON t."Id"=b."CourseInfoTypeId"
    WHERE b."CourseId"=c."Id" AND NOT t."IsDeleted"
) info ON true
LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object(
               'question_id',q."Id",'question',q."Question",'answer',q."Answer",'sort_order',q."Order"
           ) ORDER BY q."Order",q."Id") AS items
    FROM public."CourseQuestions" q WHERE q."CourseId"=c."Id" AND NOT q."IsDeleted"
) questions ON true
LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object(
               'material_id',t.code||':'||r."ItemId"::text,'source_code',t.code,'source_id',r."ItemId",
               'entity_type_id',r."ItemTypeId",'sort_order',r."Order",'relation_source','RecommendedItems'
           ) ORDER BY r."Order" NULLS LAST,r."ItemTypeId",r."ItemId") AS items
    FROM public."RecommendedItems" r
    LEFT JOIN (VALUES
        ('8b440b1a-00c3-423a-9bae-3376475eb203'::uuid,'courses'::text),
        ('8ede4179-0faf-407d-a4fc-1d94f9a63089'::uuid,'articles'),
        ('ece4acf3-5dd3-47b9-9f08-99c0d6203cc7'::uuid,'webinars'),
        ('142c23e2-bf71-4a73-b12e-6b1b5e4d47cc'::uuid,'podcasts'),
        ('da1ad865-8605-4ab1-9f6c-4489a26fbc35'::uuid,'documents'),
        ('7ac1c8c3-18b8-42ea-92ea-fcc10a6d496f'::uuid,'calculators')
    ) t(type_id,code) ON t.type_id=r."ItemTypeId"
    WHERE r."Id"=c."Id"
) related ON true;