-- PostgreSQL 15+.
-- Prerequisite: reco.duration_to_seconds(text), see duration_to_seconds.sql.
-- One row per podcast, including unpublished/deleted source records.
-- Access policy is supplied separately by reco.material_access.


CREATE MATERIALIZED VIEW IF NOT EXISTS reco.podcast_source AS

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
)
SELECT
    'podcasts:' || p."Id"::text AS material_id,
    'podcasts'::text AS source_code,
    p."Id" AS source_id,

    nullif(btrim(p."Title"), '') AS title,
    nullif(btrim(p."TitleNavigation"), '') AS navigation_title,
    nullif(btrim(p."TitleTag"), '') AS title_tag,
    nullif(btrim(p."Description"), '') AS description,
    nullif(btrim(p."DescriptionExt"), '') AS description_ext,
    nullif(btrim(p."DescriptionTag"), '') AS description_tag,

    -- These are source paths, not verified absolute URLs.
    nullif(btrim(p."Url"), '') AS url_slug,
    nullif(btrim(p."ImageUrl"), '') AS image_path,
    p."VideoId" AS video_id,

    p."Duration" AS duration_raw,
    duration.seconds AS duration_seconds,
    duration.seconds / 60.0 AS duration_minutes,
    p."Published" AS published_at,
    p."Created" AS source_created_at,
    -- This timestamp covers Podcasts only, not its child tables.
    p."Modified" AS source_modified_at,

    settings."Id" AS content_settings_id,
    coalesce(settings.settings_count, 0) AS content_settings_count,
    coalesce(meta.topics, '[]'::jsonb) AS topics,
    coalesce(meta.tags, '[]'::jsonb) AS tags,
    coalesce(meta.industries, '[]'::jsonb) AS industries,
    coalesce(authors.items, '[]'::jsonb) AS authors,
    coalesce(experts.items, '[]'::jsonb) AS experts,
    coalesce(details.items, '[]'::jsonb) AS content_blocks,
    coalesce(files.items, '[]'::jsonb) AS file_refs,
    coalesce(related.items, '[]'::jsonb) AS related_materials,

    -- Append new columns to preserve CREATE OR REPLACE VIEW compatibility.
    -- Source aggregate and individual votes are separate observations.
    p."Rating" AS rating_source,
    votes.rating_avg AS rating_votes_avg,
    coalesce(votes.rating_count, 0::bigint) AS rating_votes_count,
    coalesce(meta.audience_labels, '[]'::jsonb) AS audience_labels,
    coalesce(meta.industries, '[]'::jsonb) AS industry_labels

FROM public."Podcasts" p
CROSS JOIN LATERAL (
    SELECT reco.duration_to_seconds(p."Duration") AS seconds
) duration

-- Always match both parts of the polymorphic relation.
LEFT JOIN LATERAL (
    SELECT s."Id", count(*) OVER () AS settings_count
    FROM public."ContentSettings" s
    WHERE s."EntityId" = p."Id"
      AND s."EntityTypeId" = '142c23e2-bf71-4a73-b12e-6b1b5e4d47cc'::uuid
    ORDER BY s."Modified" DESC NULLS LAST,
             s."Created" DESC NULLS LAST, s."Id"
    LIMIT 1
) settings ON true

-- Aggregate each independent one-to-many relation before joining it.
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
        ) FILTER (WHERE t.kind = 'industry') AS industries,
        jsonb_agg(
            jsonb_build_object('id', t.id, 'title', t.title, 'sort_order', t.sort_order)
            ORDER BY t.sort_order NULLS LAST, t.id
        ) FILTER (WHERE t.kind = 'audience') AS audience_labels
    FROM taxonomy t
    WHERE t.settings_id = settings."Id"
) meta ON true

LEFT JOIN LATERAL (
    SELECT jsonb_agg(
        jsonb_build_object(
            'author_id', a."Id",
            'title', nullif(btrim(a."Title"), ''),
            'description', nullif(btrim(a."Description"), ''),
            'description_ext', nullif(btrim(a."DescriptionExt"), ''),
            'url_slug', nullif(btrim(a."Url"), ''),
            'image_path', nullif(btrim(a."ImageUrl"), ''),
            'sort_order', l."Order",
            'is_placeholder', coalesce(btrim(a."Title") ~* '^Автор материала [0-9]+$', false)
        ) ORDER BY l."Order" NULLS LAST, a."Id"
    ) AS items
    FROM public."PodcastAuthorBindings" l
    JOIN public."Authors" a ON a."Id" = l."AuthorId"
    WHERE l."PodcastId" = p."Id" AND NOT a."IsDeleted"
) authors ON true

LEFT JOIN LATERAL (
    SELECT jsonb_agg(
        jsonb_build_object(
            'expert_id', e."Id",
            'title', nullif(btrim(e."Title"), ''),
            'position', nullif(btrim(e."Position"), ''),
            'company', nullif(btrim(e."Company"), ''),
            'photo_path', nullif(btrim(e."PhotoUrl"), ''),
            'sort_order', e."Order",
            'is_placeholder', coalesce(btrim(e."Title") ~* '^Эксперт подкаста [0-9]+$', false)
        ) ORDER BY e."Order" NULLS LAST, e."Id"
    ) AS items
    FROM public."PodcastExperts" e
    WHERE e."PodcastId" = p."Id"
) experts ON true

LEFT JOIN LATERAL (
    -- PodcastDetails contains outline points, not a transcript.
    SELECT jsonb_agg(
        jsonb_build_object(
            'block_id', 'PodcastDetails:' || d."Id"::text,
            'kind', 'outline_item',
            'title', nullif(btrim(d."Title"), ''),
            'text', nullif(btrim(d."Description"), ''),
            'sort_order', d."Order",
            'is_main', d."IsMain",
            'source_refs', jsonb_build_array(jsonb_build_object(
                'table', 'PodcastDetails', 'id', d."Id",
                'fields', jsonb_build_array('Title', 'Description')
            ))
        ) ORDER BY d."Order" NULLS LAST, d."Id"
    ) AS items
    FROM public."PodcastDetails" d
    WHERE d."PodcastId" = p."Id"
) details ON true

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
    FROM public."PodcastFiles" l
    LEFT JOIN public."Files" f ON f."Id" = l."FileId"
    WHERE l."PodcastId" = p."Id"
) files ON true

LEFT JOIN LATERAL (
    -- In this dump RecommendedItems.Id identifies the source material.
    -- There is no declared FK from it to Podcasts.
    SELECT jsonb_agg(
        jsonb_build_object(
            'material_id', types.source_code || ':' || r."ItemId"::text,
            'source_code', types.source_code,
            'source_id', r."ItemId",
            'entity_type_id', r."ItemTypeId",
            'sort_order', r."Order"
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
    WHERE r."Id" = p."Id"
) related ON true

LEFT JOIN LATERAL (
    -- Count vote records, not unique users: UserId is nullable and not unique.
    -- The rating scale in this dump is 1..5. No votes -> NULL average, 0 count.
    SELECT avg(ur."Value"::numeric) AS rating_avg,
           count(*) AS rating_count
    FROM public."UserRatings" ur
    WHERE ur."EntityId" = p."Id"
      AND ur."EntityTypeId" = '142c23e2-bf71-4a73-b12e-6b1b5e4d47cc'::uuid
      AND NOT ur."IsDeleted"
      AND ur."Value" BETWEEN 1 AND 5
) votes ON true;
CREATE UNIQUE INDEX podcast_id_idx ON reco.podcast_source(source_id);