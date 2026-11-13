-- PostgreSQL 15+. Requires reco.duration_to_seconds(text).
-- One row per webinar; includes unpublished/deleted source rows.
-- Live access conditions are supplied separately by reco.material_access.


CREATE MATERIALIZED VIEW IF NOT EXISTS reco.webinar_source AS

WITH taxonomy AS (
    SELECT l."ContentSettingsId" AS settings_id, 'topic'::text AS kind,
           t."Id" AS id, t."Title" AS title, l."Order" AS sort_order
    FROM public."ContentSettingsTopics" l
    JOIN public."Topics" t ON t."Id" = l."TopicId"
    WHERE NOT t."IsDeleted"
    UNION ALL
    SELECT l."ContentSettingsId", 'tag', t."Id", t."Title", l."Order"
    FROM public."ContentSettingsTags" l
    JOIN public."Tags" t ON t."Id" = l."TagId"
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
), author_rows AS (
    SELECT l."WebinarId" AS webinar_id,
           'Authors:' || l."AuthorId"::text AS author_key,
           l."AuthorId" AS author_id, 'Authors'::text AS source_table,
           a."Title"::text AS title,
           a."Description"::text AS description,
           a."DescriptionExt"::text AS description_ext,
           NULL::text AS position, NULL::text AS company,
           a."Url"::text AS url_slug, a."ImageUrl"::text AS image_path,
           l."Order" AS sort_order,
           'WebinarAuthorBindings'::text AS origin,
           coalesce(btrim(a."Title") ~* '^Автор материала [0-9]+$', false) AS is_placeholder,
           (a."Id" IS NOT NULL AND NOT a."IsDeleted") AS is_available
    FROM public."WebinarAuthorBindings" l
    LEFT JOIN public."Authors" a ON a."Id" = l."AuthorId"
    UNION ALL
    -- Legacy IDs belong to a separate table. Do not infer identical people
    -- from placeholder names or merge IDs across namespaces.
    SELECT l."WebinarId",
           'WebinarAuthorsLegacy:' || l."Id"::text,
           l."Id", 'WebinarAuthorsLegacy', l."Title"::text,
           NULL::text, NULL::text, l."Position"::text, l."Company"::text,
           NULL::text, l."ImageUrl"::text, l."Order",
           'WebinarAuthorsLegacy',
           coalesce(btrim(l."Title") ~* '^Спикер вебинара [0-9]+$', false),
           true
    FROM public."WebinarAuthorsLegacy" l
)
SELECT
    'webinars:' || w."Id"::text AS material_id,
    'webinars'::text AS source_type,
    w."Id" AS source_id,
    w."Title"::text AS title,
    nullif(btrim(w."Description"), '') AS description,
    NULL::text AS target_audience_text,
    NULL::text AS target_text,
    coalesce(meta.topics, '[]'::jsonb) AS topics,
    coalesce(meta.tags, '[]'::jsonb) AS tags,
    coalesce(meta.industry_labels, '[]'::jsonb) AS industry_labels,
    coalesce(meta.audience_labels, '[]'::jsonb) AS audience_labels,
    ceil(duration.seconds / 60.0)::integer AS duration_minutes,
    -- A source slug; canonical URL construction belongs to preparation.
    nullif(btrim(w."Url"), '') AS url,
    coalesce(authors.items, '[]'::jsonb) AS authors,
    coalesce(info.items, '[]'::jsonb) AS outline,
    coalesce(related.items, '[]'::jsonb) AS related_materials,
    jsonb_build_object(
        'missing_author', authors.ref_count = 0,
        -- No nonblank programme points; not a test for a video transcript.
        'missing_content_blocks', info.text_count = 0
    ) AS quality_flags,

    -- Raw inputs and provenance for preparation.
    nullif(btrim(w."DescriptionExt"), '') AS description_ext,
    nullif(btrim(w."TitleNavigation"), '') AS navigation_title,
    nullif(btrim(w."TitleTag"), '') AS title_tag,
    nullif(btrim(w."DescriptionTag"), '') AS description_tag,
    w."Duration" AS duration_raw,
    duration.seconds AS duration_seconds,
    nullif(btrim(w."ImageUrl"), '') AS image_path,
    w."VideoId" AS video_id,
    coalesce(files.items, '[]'::jsonb) AS file_refs,
    info.block_count AS source_blocks_count,
    info.text_count AS source_text_blocks_count,
    authors.ref_count AS author_refs_count,

    -- Webinars has no Published column. Preserve the metadata date.
    settings."Published" AS published_at,
    w."StartsAt" AS starts_at,
    w."EndsAt" AS ends_at,
    w."CompletedAt" AS completed_at,
    w."StartType"::text AS start_type,
    w."StateId" AS state_id,
    w."Created" AS source_created_at,
    w."Modified" AS source_modified_at,
    settings."Id" AS content_settings_id,
    coalesce(settings.settings_count, 0) AS content_settings_count,
    w."Rating" AS rating_source,
    votes.rating_avg AS rating_votes_avg,
    coalesce(votes.rating_count, 0::bigint) AS rating_votes_count

FROM public."Webinars" w
LEFT JOIN LATERAL (
    SELECT reco.duration_to_seconds(w."Duration") AS seconds
) duration ON true

LEFT JOIN LATERAL (
    SELECT s."Id", s."Published", count(*) OVER () AS settings_count
    FROM public."ContentSettings" s
    WHERE s."EntityId" = w."Id"
      AND s."EntityTypeId" = 'ece4acf3-5dd3-47b9-9f08-99c0d6203cc7'::uuid
    ORDER BY s."Modified" DESC NULLS LAST,
             s."Created" DESC NULLS LAST, s."Id"
    LIMIT 1
) settings ON true

LEFT JOIN LATERAL (
    SELECT
        jsonb_agg(
            jsonb_build_object('id', t.id, 'title', t.title, 'sort_order', t.sort_order)
            ORDER BY t.sort_order NULLS LAST, t.id
        ) FILTER (WHERE t.kind = 'topic') AS topics,
        jsonb_agg(
            jsonb_build_object('id', t.id, 'title', t.title, 'sort_order', t.sort_order)
            ORDER BY t.sort_order NULLS LAST, t.id
        ) FILTER (WHERE t.kind = 'tag') AS tags,
        jsonb_agg(
            jsonb_build_object('id', t.id, 'title', t.title, 'sort_order', t.sort_order)
            ORDER BY t.sort_order NULLS LAST, t.id
        ) FILTER (WHERE t.kind = 'industry') AS industry_labels,
        jsonb_agg(
            jsonb_build_object('id', t.id, 'title', t.title, 'sort_order', t.sort_order)
            ORDER BY t.sort_order NULLS LAST, t.id
        ) FILTER (WHERE t.kind = 'audience') AS audience_labels
    FROM taxonomy t
    WHERE t.settings_id = settings."Id"
) meta ON true

LEFT JOIN LATERAL (
    SELECT count(*) AS ref_count,
           jsonb_agg(
               jsonb_build_object(
                   'author_key', a.author_key,
                   'author_id', a.author_id,
                   'source_table', a.source_table,
                   'title', nullif(btrim(a.title), ''),
                   'description', nullif(btrim(a.description), ''),
                   'description_ext', nullif(btrim(a.description_ext), ''),
                   'position', nullif(btrim(a.position), ''),
                   'company', nullif(btrim(a.company), ''),
                   'url_slug', nullif(btrim(a.url_slug), ''),
                   'image_path', nullif(btrim(a.image_path), ''),
                   'sort_order', a.sort_order,
                   'ref_sources', jsonb_build_array(a.origin),
                   'is_placeholder', a.is_placeholder
               ) ORDER BY a.sort_order NULLS LAST, a.author_key
           ) FILTER (WHERE a.is_available) AS items
    FROM author_rows a
    WHERE a.webinar_id = w."Id"
) authors ON true

LEFT JOIN LATERAL (
    SELECT count(*) AS block_count,
           count(*) FILTER (WHERE i.title IS NOT NULL OR i.description IS NOT NULL) AS text_count,
           jsonb_agg(
               jsonb_build_object(
                   'block_id', 'WebinarInfoBindings:' || i."Id"::text,
                   'kind', 'outline_item',
                   'title', i.title,
                   'text', i.description,
                   'sort_order', i."Order",
                   'is_main', i."IsMain",
                   'source_refs', jsonb_build_array(jsonb_build_object(
                       'table', 'WebinarInfoBindings', 'id', i."Id",
                       'fields', jsonb_build_array('Title', 'Description')
                   ))
               ) ORDER BY i."Order" NULLS LAST, i."Id"
           ) AS items
    FROM (
        SELECT raw.*,
               nullif(btrim(raw."Title"::text,
                   E' \t\n\r' || chr(160) || chr(8239) || chr(8203) || chr(65279)
               ), '') AS title,
               nullif(btrim(raw."Description"::text,
                   E' \t\n\r' || chr(160) || chr(8239) || chr(8203) || chr(65279)
               ), '') AS description
        FROM public."WebinarInfoBindings" raw
        WHERE raw."WebinarId" = w."Id"
    ) i
) info ON true

LEFT JOIN LATERAL (
    SELECT jsonb_agg(
        jsonb_build_object(
            'file_id', l."FileId",
            'sort_order', l."Order",
            'file_found', f."Id" IS NOT NULL,
            'is_deleted', f."IsDeleted",
            'url', f."Url"
        ) ORDER BY l."Order" NULLS LAST, l."FileId"
    ) AS items
    FROM public."WebinarFiles" l
    LEFT JOIN public."Files" f ON f."Id" = l."FileId"
    WHERE l."WebinarId" = w."Id"
) files ON true

LEFT JOIN LATERAL (
    SELECT jsonb_agg(
        jsonb_build_object(
            'material_id', types.source_code || ':' || r."ItemId"::text,
            'source_code', types.source_code,
            'source_id', r."ItemId",
            'entity_type_id', r."ItemTypeId",
            'sort_order', r."Order",
            'relation_source', 'RecommendedItems'
        ) ORDER BY r."Order" NULLS LAST, r."ItemTypeId", r."ItemId"
    ) AS items
    FROM public."RecommendedItems" r
    LEFT JOIN (VALUES
        ('8b440b1a-00c3-423a-9bae-3376475eb203'::uuid, 'courses'::text),
        ('8ede4179-0faf-407d-a4fc-1d94f9a63089'::uuid, 'articles'),
        ('ece4acf3-5dd3-47b9-9f08-99c0d6203cc7'::uuid, 'webinars'),
        ('142c23e2-bf71-4a73-b12e-6b1b5e4d47cc'::uuid, 'podcasts'),
        ('da1ad865-8605-4ab1-9f6c-4489a26fbc35'::uuid, 'documents')
    ) AS types(entity_type_id, source_code)
      ON types.entity_type_id = r."ItemTypeId"
    WHERE r."Id" = w."Id"
) related ON true

LEFT JOIN LATERAL (
    SELECT avg(ur."Value"::numeric) AS rating_avg,
           count(*) AS rating_count
    FROM public."UserRatings" ur
    WHERE ur."EntityId" = w."Id"
      AND ur."EntityTypeId" = 'ece4acf3-5dd3-47b9-9f08-99c0d6203cc7'::uuid
      AND NOT ur."IsDeleted"
      AND ur."Value" BETWEEN 1 AND 5
) votes ON true;

CREATE UNIQUE INDEX webinar_source_id_idx ON reco.webinar_source(source_id);