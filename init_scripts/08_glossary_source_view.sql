-- PostgreSQL 15+. Requires reco.duration_to_seconds(text).
-- One row per glossary entry; live access is checked separately.


CREATE MATERIALIZED VIEW IF NOT EXISTS reco.glossary_source AS

SELECT
    'glossary:' || g."Id"::text AS material_id,
    'glossary'::text AS source_type,
    g."Id" AS source_id,
    g."Title"::text AS title,
    nullif(btrim(g."Description"), '') AS description,
    NULL::text AS target_audience_text,
    NULL::text AS target_text,
    -- No ContentSettings or explicit audience taxonomy for this source.
    '[]'::jsonb AS topics,
    '[]'::jsonb AS tags,
    '[]'::jsonb AS industry_labels,
    '[]'::jsonb AS audience_labels,
    ceil(duration.seconds / 60.0)::integer AS duration_minutes,
    nullif(btrim(g."Url"), '') AS url,
    CASE WHEN author."Id" IS NOT NULL AND NOT author."IsDeleted"
         THEN jsonb_build_array(jsonb_build_object(
             'author_id', author."Id",
             'title', nullif(btrim(author."Title"), ''),
             'description', nullif(btrim(author."Description"), ''),
             'description_ext', nullif(btrim(author."DescriptionExt"), ''),
             'url_slug', nullif(btrim(author."Url"), ''),
             'image_path', nullif(btrim(author."ImageUrl"), ''),
             'sort_order', 0,
             'ref_sources', jsonb_build_array('Glossary.AuthorId'),
             'is_placeholder', coalesce(
                 btrim(author."Title") ~* '^Автор материала [0-9]+$', false
             )
         ))
         ELSE '[]'::jsonb END AS authors,
    -- Headings may be extracted from HTML during preparation.
    '[]'::jsonb AS outline,
    coalesce(related.items, '[]'::jsonb) AS related_materials,
    jsonb_build_object(
        'missing_author', g."AuthorId" IS NULL,
        'missing_content_blocks', blocks.html_count = 0
    ) AS quality_flags,

    -- Raw inputs and provenance for preparation.
    nullif(btrim(g."TitleNavigation"), '') AS navigation_title,
    nullif(btrim(g."TitleTag"), '') AS title_tag,
    nullif(btrim(g."DescriptionTag"), '') AS description_tag,
    nullif(btrim(g."Letter"), '') AS letter,
    coalesce(blocks.items, '[]'::jsonb) AS content_blocks,
    blocks.block_count AS source_blocks_count,
    blocks.html_count AS source_blocks_with_html_count,
    g."AuthorId" AS source_author_id,
    CASE WHEN g."AuthorId" IS NULL THEN 0 ELSE 1 END AS author_refs_count,
    g."Duration" AS duration_raw,
    duration.seconds AS duration_seconds,
    g."Published" AS published_at,
    g."Created" AS source_created_at,
    g."Modified" AS source_modified_at,

    -- No source Rating and no verified glossary discriminator in UserRatings.
    -- NULL count means unsupported aggregation, not zero observed votes.
    NULL::numeric AS rating_source,
    NULL::numeric AS rating_votes_avg,
    NULL::bigint AS rating_votes_count,
    false AS rating_aggregation_supported

FROM public."Glossary" g
LEFT JOIN public."Authors" author ON author."Id" = g."AuthorId"
LEFT JOIN LATERAL (
    SELECT reco.duration_to_seconds(g."Duration") AS seconds
) duration ON true

LEFT JOIN LATERAL (
    SELECT count(*) AS block_count,
           count(e.html) AS html_count,
           jsonb_agg(
               jsonb_build_object(
                   'block_id', 'GlossaryEmbedItems:' || e."Id"::text,
                   'kind', 'embed_item',
                   'type_raw', e."Type",
                   'html', e.html,
                   'params_raw', e."Params"::text,
                   'sort_order', e."Order",
                   'source_refs', jsonb_build_array(jsonb_build_object(
                       'table', 'GlossaryEmbedItems', 'id', e."Id",
                       'fields', jsonb_build_array('HtmlContent', 'Params')
                   ))
               ) ORDER BY e."Order" NULLS LAST, e."Id"
           ) AS items
    FROM (
        SELECT raw.*,
               nullif(btrim(raw."HtmlContent"::text,
                   E' \t\n\r' || chr(160) || chr(8239) || chr(8203) || chr(65279)
               ), '') AS html
        FROM public."GlossaryEmbedItems" raw
        WHERE raw."GlossaryId" = g."Id" AND (raw."Type" IS NULL OR raw."Type" NOT IN (5, 6, 8, 9))
    ) e
) blocks ON true

LEFT JOIN LATERAL (
    -- RecommendedItems.Id acts as the source material ID in this dump.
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
        ('da1ad865-8605-4ab1-9f6c-4489a26fbc35'::uuid, 'documents'),
        ('7ac1c8c3-18b8-42ea-92ea-fcc10a6d496f'::uuid, 'calculators')
    ) AS types(entity_type_id, source_code)
      ON types.entity_type_id = r."ItemTypeId"
    WHERE r."Id" = g."Id"
) related ON true;
CREATE UNIQUE INDEX glossary_source_id_idx ON reco.glossary_source(source_id);