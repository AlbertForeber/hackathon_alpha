-- PostgreSQL 15+. One row per document; access is checked separately.
-- No dependency on duration_to_seconds: Documents has no duration column.


CREATE MATERIALIZED VIEW IF NOT EXISTS reco.document_source AS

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
    'documents:' || d."Id"::text AS material_id,
    'documents'::text AS source_code,
    d."Id" AS source_id,
    nullif(btrim(d."Title"), '') AS title,
    nullif(btrim(d."TitleNavigation"), '') AS navigation_title,
    nullif(btrim(d."TitleTag"), '') AS title_tag,
    -- Preserve HTML here; parsing and text deduplication happen in the ETL.
    nullif(btrim(d."Description"), '') AS description,
    nullif(btrim(d."DescriptionTag"), '') AS description_tag,
    nullif(btrim(d."Url"), '') AS url_slug,
    nullif(btrim(d."ImageUrl"), '') AS image_path,

    -- DocumentTypes is a category, not an access type or a file extension.
    d."TypeId" AS document_type_id,
    nullif(btrim(dt."Title"), '') AS document_type_title,
    nullif(btrim(d."Extension"), '') AS file_extension,
    d."Size" AS file_size_raw,
    -- Never substitute Created/Modified for an unknown publication date.
    d."Published" AS published_at,
    d."Created" AS source_created_at,
    d."Modified" AS source_modified_at,

    settings."Id" AS content_settings_id,
    coalesce(settings.settings_count, 0) AS content_settings_count,
    coalesce(meta.topics, '[]'::jsonb) AS topics,
    coalesce(meta.tags, '[]'::jsonb) AS tags,
    coalesce(meta.industries, '[]'::jsonb) AS industries,
    coalesce(blocks.items, '[]'::jsonb) AS content_blocks,
    coalesce(files.items, '[]'::jsonb) AS file_refs,
    coalesce(linked.items, '[]'::jsonb) AS linked_documents,
    coalesce(related.items, '[]'::jsonb) AS related_materials,

    -- Documents has no source Rating column. NULL is not a zero rating.
    NULL::numeric AS rating_source,
    votes.rating_avg AS rating_votes_avg,
    coalesce(votes.rating_count, 0::bigint) AS rating_votes_count,
    coalesce(meta.audience_labels, '[]'::jsonb) AS audience_labels,
    coalesce(meta.industries, '[]'::jsonb) AS industry_labels

FROM public."Documents" d
LEFT JOIN public."DocumentTypes" dt ON dt."Id" = d."TypeId"
                                  AND NOT dt."IsDeleted"

LEFT JOIN LATERAL (
    SELECT s."Id", count(*) OVER () AS settings_count
    FROM public."ContentSettings" s
    WHERE s."EntityId" = d."Id"
      AND s."EntityTypeId" = 'da1ad865-8605-4ab1-9f6c-4489a26fbc35'::uuid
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
            'block_id', 'DocumentEmbedItems:' || e."Id"::text,
            'kind', 'embed_item',
            'type_raw', e."Type",
            'html', nullif(btrim(e."HtmlContent"), ''),
            -- Params is citext, not a guaranteed JSON value.
            'params_raw', e."Params"::text,
            'sort_order', e."Order",
            'source_refs', jsonb_build_array(jsonb_build_object(
                'table', 'DocumentEmbedItems', 'id', e."Id",
                'fields', jsonb_build_array('HtmlContent', 'Params')
            ))
        ) ORDER BY e."Order" NULLS LAST, e."Id"
    ) AS items
    FROM public."DocumentEmbedItems" e
    WHERE e."DocumentId" = d."Id" AND (e."Type" IS NULL OR e."Type" NOT IN (5, 6, 8, 9))
) blocks ON true

LEFT JOIN LATERAL (
    -- Preserve both references without assuming which is authoritative.
    SELECT jsonb_agg(
        jsonb_build_object(
            'source_field', ref.source_field,
            'file_id', ref.file_id,
            'file_found', f."Id" IS NOT NULL,
            'is_deleted', f."IsDeleted",
            'url', f."Url",
            'extension', f."Extension",
            'size_raw', f."Size"
        ) ORDER BY ref.source_field
    ) AS items
    FROM (VALUES
        ('FileId'::text, d."FileId"),
        ('FileIdNew', d."FileIdNew")
    ) AS ref(source_field, file_id)
    LEFT JOIN public."Files" f ON f."Id" = ref.file_id
    WHERE ref.file_id IS NOT NULL
) files ON true

LEFT JOIN LATERAL (
    -- Directed document-to-document links; do not add reverse edges.
    SELECT jsonb_agg(
        jsonb_build_object(
            'material_id', 'documents:' || l."LinkedDocumentId"::text,
            'source_code', 'documents',
            'source_id', l."LinkedDocumentId",
            'sort_order', l."Order",
            'relation_source', 'DocumentBindings'
        ) ORDER BY l."Order" NULLS LAST, l."LinkedDocumentId"
    ) AS items
    FROM public."DocumentBindings" l
    WHERE l."DocumentId" = d."Id"
) linked ON true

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
        ('da1ad865-8605-4ab1-9f6c-4489a26fbc35'::uuid, 'documents')
    ) AS types(entity_type_id, source_code)
      ON types.entity_type_id = r."ItemTypeId"
    WHERE r."Id" = d."Id"
) related ON true

LEFT JOIN LATERAL (
    SELECT avg(ur."Value"::numeric) AS rating_avg,
           count(*) AS rating_count
    FROM public."UserRatings" ur
    WHERE ur."EntityId" = d."Id"
      AND ur."EntityTypeId" = 'da1ad865-8605-4ab1-9f6c-4489a26fbc35'::uuid
      AND NOT ur."IsDeleted"
      AND ur."Value" BETWEEN 1 AND 5
) votes ON true;
CREATE UNIQUE INDEX document_source_id_idx ON reco.document_source(source_id);