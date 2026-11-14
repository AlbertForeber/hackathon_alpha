-- PostgreSQL 16+ (IS JSON OBJECT). No duration helper is required.
-- Canonical materials are CalculatorPages, not a union of two catalogues.


CREATE MATERIALIZED VIEW IF NOT EXISTS reco.calculator_source AS

WITH rating_types(entity_type_id, is_primary) AS (
    VALUES
        ('7ac1c8c3-18b8-42ea-92ea-fcc10a6d496f'::uuid, true),
        ('72dfaf58-4e43-4b92-a1cd-5f8b5de739b4'::uuid, false)
)
SELECT
    'calculators:' || p."Id"::text AS material_id,
    'calculators'::text AS source_type,
    p."Id" AS source_id,
    p."Title"::text AS title,
    nullif(btrim(p."Description"), '') AS description,
    NULL::text AS target_audience_text,
    NULL::text AS target_text,
    '[]'::jsonb AS topics,
    '[]'::jsonb AS tags,
    '[]'::jsonb AS industry_labels,
    '[]'::jsonb AS audience_labels,
    NULL::integer AS duration_minutes,
    nullif(btrim(p."Url"), '') AS url,
    -- Author metadata does not apply to calculators.
    '[]'::jsonb AS authors,
    '[]'::jsonb AS outline,
    coalesce(related.items, '[]'::jsonb) AS related_materials,
    jsonb_build_object(
        'missing_content_blocks', blocks.html_count = 0
    ) AS quality_flags,

    -- Source text remains separate for later HTML parsing and deduplication.
    nullif(btrim(p."TitleNavigation"), '') AS navigation_title,
    nullif(btrim(p."TitleTag"), '') AS title_tag,
    nullif(btrim(p."DescriptionTag"), '') AS description_tag,
    nullif(btrim(p."ImageUrl"), '') AS image_path,
    coalesce(blocks.items, '[]'::jsonb) AS content_blocks,
    blocks.block_count AS source_blocks_count,
    blocks.html_count AS source_blocks_with_html_count,

    c."Id" AS calculator_id,
    (c."Id" IS NOT NULL) AS calculator_found,
    CASE WHEN c."Id" IS NULL THEN NULL
         WHEN widget.calculator_ref_id IS NOT NULL THEN 'embed_item'
         ELSE 'shared_id_fallback' END AS calculator_ref_source,
    coalesce(widget.widget_count, 0) AS calculator_widget_count,
    widget.block_id AS calculator_widget_block_id,
    CASE WHEN c."Id" IS NOT NULL THEN jsonb_build_object(
        'calculator_id', c."Id",
        'title', nullif(btrim(c."Title"), ''),
        'description', nullif(btrim(c."Description"), ''),
        'title_tag', nullif(btrim(c."TitleTag"), ''),
        'description_tag', nullif(btrim(c."DescriptionTag"), ''),
        'url_slug', nullif(btrim(c."Url"), ''),
        'image_path', nullif(btrim(c."ImageUrl"), ''),
        'rating_group_id', c."RatingGroupId",
        'source_modified_at', c."Modified"
    ) END AS calculator_metadata,

    p."Published" AS published_at,
    p."Created" AS source_created_at,
    p."Modified" AS source_modified_at,
    p."RatingGroupId" AS rating_group_id,
    -- Neither catalogue contains a source aggregate Rating.
    NULL::numeric AS rating_source,
    votes.rating_avg AS rating_votes_avg,
    coalesce(votes.rating_count, 0::bigint) AS rating_votes_count,
    (SELECT entity_type_id FROM rating_types WHERE is_primary) AS rating_votes_entity_type_id,
    coalesce(votes.by_type, '[]'::jsonb) AS rating_votes_by_type,
    true AS rating_aggregation_supported

FROM public."CalculatorPages" p

LEFT JOIN LATERAL (
    -- Type 14 contains the calculator reference. Params is citext.
    SELECT e."Id" AS block_id, count(*) OVER () AS widget_count,
           nullif(btrim(CASE WHEN e."Params"::text IS JSON OBJECT
               THEN e."Params"::text::jsonb #>> '{calculator,id}' END), '') AS calculator_ref_id
    FROM public."CalculatorPageEmbedItems" e
    WHERE e."CalculatorPageId" = p."Id" AND e."Type" = 14
    ORDER BY e."Order" NULLS LAST, e."Id"
    LIMIT 1
) widget ON true

-- In this dump the page and calculator IDs coincide. Prefer the explicit
-- widget reference; the fallback is marked in calculator_ref_source.
-- Comparing text avoids UUID cast errors for malformed source references.
LEFT JOIN public."Calculators" c
  ON c."Id"::text = lower(coalesce(widget.calculator_ref_id, p."Id"::text))

LEFT JOIN LATERAL (
    SELECT count(*) AS block_count,
           count(e.html) AS html_count,
           jsonb_agg(
               jsonb_build_object(
                   'block_id', 'CalculatorPageEmbedItems:' || e."Id"::text,
                   'kind', CASE WHEN e."Type" = 14 THEN 'calculator_widget' ELSE 'embed_item' END,
                   'type_raw', e."Type",
                   'html', e.html,
                   'params_raw', e."Params"::text,
                   'sort_order', e."Order",
                   'source_refs', jsonb_build_array(jsonb_build_object(
                       'table', 'CalculatorPageEmbedItems', 'id', e."Id",
                       'fields', jsonb_build_array('HtmlContent', 'Params')
                   ))
               ) ORDER BY e."Order" NULLS LAST, e."Id"
           ) AS items
    FROM (
        SELECT raw.*,
               nullif(btrim(raw."HtmlContent"::text,
                   E' \t\n\r' || chr(160) || chr(8239) || chr(8203) || chr(65279)
               ), '') AS html
        FROM public."CalculatorPageEmbedItems" raw
        WHERE raw."CalculatorPageId" = p."Id" AND (raw."Type" IS NULL OR raw."Type" NOT IN (5, 6, 8, 9))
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
        ('da1ad865-8605-4ab1-9f6c-4489a26fbc35'::uuid, 'documents'),
        ('7ac1c8c3-18b8-42ea-92ea-fcc10a6d496f'::uuid, 'calculators')
    ) AS types(entity_type_id, source_code)
      ON types.entity_type_id = r."ItemTypeId"
    WHERE r."Id" = p."Id"
) related ON true

LEFT JOIN LATERAL (
    -- A separate row per discriminator; do not merge the two rating types.
    -- Scalar fields select the primary type. Preserve all supported types.
    SELECT max(r.rating_avg) FILTER (WHERE r.is_primary) AS rating_avg,
           max(r.rating_count) FILTER (WHERE r.is_primary) AS rating_count,
           jsonb_agg(jsonb_build_object(
               'entity_type_id', r.entity_type_id,
               'is_primary', r.is_primary,
               'rating_avg', r.rating_avg,
               'rating_count', r.rating_count
           ) ORDER BY r.is_primary DESC, r.entity_type_id) AS by_type
    FROM (
        SELECT ur."EntityTypeId" AS entity_type_id, rt.is_primary,
               avg(ur."Value"::numeric) AS rating_avg,
               count(*) AS rating_count
        FROM public."UserRatings" ur
        JOIN rating_types rt ON rt.entity_type_id = ur."EntityTypeId"
        -- Votes are scoped to the canonical page ID, shared with the widget
        -- in this dump. Each UserRatings row participates at most once.
        WHERE ur."EntityId" = p."Id"
          AND NOT ur."IsDeleted" AND ur."Value" BETWEEN 1 AND 5
        GROUP BY ur."EntityTypeId", rt.is_primary
    ) r
) votes ON true;

CREATE UNIQUE INDEX calculator_source_id_idx ON reco.calculator_source(source_id);