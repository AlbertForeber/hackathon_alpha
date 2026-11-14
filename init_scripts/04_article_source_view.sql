-- PostgreSQL 16+ (IS JSON ARRAY).
-- Requires reco.duration_to_seconds(text) from duration_to_seconds.sql.
-- Source view for preparing reco.materials; not a replacement for the ETL.


CREATE MATERIALIZED VIEW IF NOT EXISTS reco.article_source AS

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
), author_refs AS (
    SELECT l."ArticleId" AS article_id, l."AuthorId" AS author_id,
           l."Order" AS sort_order, 'ArticleAuthorBindings'::text AS origin
    FROM public."ArticleAuthorBindings" l
    UNION ALL
    SELECT a."Id", a."AuthorId", NULL::integer, 'Articles.AuthorId'
    FROM public."Articles" a
    WHERE a."AuthorId" IS NOT NULL
), unique_author_refs AS (
    -- An author present in both sources appears once in the output.
    SELECT article_id, author_id, min(sort_order) AS sort_order,
           jsonb_agg(DISTINCT origin ORDER BY origin) AS ref_sources
    FROM author_refs
    GROUP BY article_id, author_id
)
SELECT
    'articles:' || a."Id"::text AS material_id,
    'articles'::text AS source_type,
    a."Id" AS source_id,
    a."Title"::text AS title,
    nullif(btrim(a."Description"), '') AS description,
    NULL::text AS target_audience_text,
    NULL::text AS target_text,
    coalesce(meta.topics, '[]'::jsonb) AS topics,
    coalesce(meta.tags, '[]'::jsonb) AS tags,
    coalesce(meta.industry_labels, '[]'::jsonb) AS industry_labels,
    coalesce(meta.audience_labels, '[]'::jsonb) AS audience_labels,
    ceil(duration.seconds / 60.0)::integer AS duration_minutes,
    -- This is still the source slug; resolve the canonical URL in the ETL.
    nullif(btrim(a."Url"), '') AS url,
    coalesce(authors.items, '[]'::jsonb) AS authors,
    CASE WHEN a."ContentHeadings"::text IS JSON ARRAY
         THEN a."ContentHeadings"::text::jsonb
         ELSE '[]'::jsonb END AS outline,
    coalesce(related.items, '[]'::jsonb) AS related_materials,
    jsonb_build_object(
        -- Literal absence of references in BOTH author sources.
        'missing_author', authors.ref_count = 0,
        -- Literal absence of nonblank HtmlContent in ArticleEmbedItems.
        -- Params can still contain text and must not be discarded.
        'missing_content_blocks', blocks.html_count = 0
    ) AS quality_flags,

    -- Raw inputs for HTML parsing, deduplication, chunking and embedding_text.
    nullif(btrim(a."CardDescription"), '') AS card_description,
    nullif(btrim(a."TitleNavigation"), '') AS navigation_title,
    nullif(btrim(a."TitleTag"), '') AS title_tag,
    nullif(btrim(a."DescriptionTag"), '') AS description_tag,
    nullif(btrim(a."Content"), '') AS legacy_content_raw,
    a."ContentHeadings"::text AS outline_raw,
    coalesce(blocks.items, '[]'::jsonb) AS content_blocks,
    blocks.block_count AS embed_blocks_count,
    blocks.html_count AS embed_html_blocks_count,
    authors.ref_count AS author_refs_count,
    a."Duration" AS duration_raw,
    duration.seconds AS duration_seconds,
    nullif(btrim(a."ImageUrl"), '') AS image_path,
    a."SubjectId" AS subject_id,
    nullif(btrim(subject."Title"), '') AS subject_title,
    a."Published" AS published_at,
    a."Created" AS source_created_at,
    -- Changes in child tables do not necessarily change this timestamp.
    a."Modified" AS source_modified_at,
    settings."Id" AS content_settings_id,
    coalesce(settings.settings_count, 0) AS content_settings_count,
    -- RatingGroupId is a dictionary reference, not an aggregate score.
    a."RatingGroupId" AS rating_group_id,
    NULL::numeric AS rating_source,
    votes.rating_avg AS rating_votes_avg,
    coalesce(votes.rating_count, 0::bigint) AS rating_votes_count

FROM public."Articles" a
LEFT JOIN public."ArticleSubjects" subject
  ON subject."Id" = a."SubjectId" AND NOT subject."IsDeleted"
CROSS JOIN LATERAL (
    SELECT reco.duration_to_seconds(a."Duration") AS seconds
) duration

LEFT JOIN LATERAL (
    SELECT s."Id", count(*) OVER () AS settings_count
    FROM public."ContentSettings" s
    WHERE s."EntityId" = a."Id"
      AND s."EntityTypeId" = '8ede4179-0faf-407d-a4fc-1d94f9a63089'::uuid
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
                   'author_id', author."Id",
                   'title', nullif(btrim(author."Title"), ''),
                   'description', nullif(btrim(author."Description"), ''),
                   'description_ext', nullif(btrim(author."DescriptionExt"), ''),
                   'url_slug', nullif(btrim(author."Url"), ''),
                   'image_path', nullif(btrim(author."ImageUrl"), ''),
                   'sort_order', ref.sort_order,
                   'ref_sources', ref.ref_sources,
                   'is_placeholder', coalesce(
                       btrim(author."Title") ~* '^Автор материала [0-9]+$', false
                   )
               ) ORDER BY ref.sort_order NULLS LAST, ref.author_id
           ) FILTER (WHERE author."Id" IS NOT NULL AND NOT author."IsDeleted") AS items
    FROM unique_author_refs ref
    LEFT JOIN public."Authors" author ON author."Id" = ref.author_id
    WHERE ref.article_id = a."Id"
) authors ON true

LEFT JOIN LATERAL (
    SELECT count(*) AS block_count,
           count(e.html) AS html_count,
           jsonb_agg(
               jsonb_build_object(
                   'block_id', 'ArticleEmbedItems:' || e."Id"::text,
                   'kind', 'embed_item',
                   'type_raw', e."Type",
                   'html', e.html,
                   'params_raw', e."Params"::text,
                   'sort_order', e."Order",
                   'source_refs', jsonb_build_array(jsonb_build_object(
                       'table', 'ArticleEmbedItems', 'id', e."Id",
                       'fields', jsonb_build_array('HtmlContent', 'Params')
                   ))
               ) ORDER BY e."Order" NULLS LAST, e."Id"
           ) AS items
    FROM (
        SELECT raw.*,
               nullif(btrim(raw."HtmlContent"::text,
                   E' \t\n\r' || chr(160) || chr(8239) || chr(8203) || chr(65279)
               ), '') AS html
        FROM public."ArticleEmbedItems" raw
        WHERE raw."ArticleId" = a."Id" AND (raw."Type" IS NULL OR raw."Type" NOT IN (5, 6, 8, 9))
    ) e
) blocks ON true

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
    WHERE r."Id" = a."Id"
) related ON true

LEFT JOIN LATERAL (
    SELECT avg(ur."Value"::numeric) AS rating_avg,
           count(*) AS rating_count
    FROM public."UserRatings" ur
    WHERE ur."EntityId" = a."Id"
      AND ur."EntityTypeId" = '8ede4179-0faf-407d-a4fc-1d94f9a63089'::uuid
      AND NOT ur."IsDeleted"
      AND ur."Value" BETWEEN 1 AND 5
) votes ON true;

CREATE UNIQUE INDEX article_source_id_idx ON reco.article_source(source_id);