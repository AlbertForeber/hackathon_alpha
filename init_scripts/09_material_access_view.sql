-- PostgreSQL 15+. Source codes must match the material cards exactly.
-- Facts about catalogue visibility and access conditions, not user entitlements.


CREATE OR REPLACE VIEW reco.material_access
WITH (security_invoker = true) AS
WITH base (
    source_code, source_id, entity_type_id, source_status_id,
    source_is_deleted, is_closed, source_access_type_id,
    has_trial, is_public, direct_cost_raw, access_details
) AS (
    SELECT 'courses', c."Id", '8b440b1a-00c3-423a-9bae-3376475eb203'::uuid,
           c."StatusId", c."IsDeleted", c."IsClosed", c."TypeId",
           c."HasTrial", NULL::boolean, c."Cost", '{}'::jsonb
    FROM public."Courses" c
    UNION ALL
    SELECT 'articles', a."Id", '8ede4179-0faf-407d-a4fc-1d94f9a63089'::uuid,
           a."StatusId", a."IsDeleted", a."IsClosed", a."TypeId",
           false, a."IsPublic", NULL::integer, '{}'::jsonb
    FROM public."Articles" a
    UNION ALL
    SELECT 'webinars', w."Id", 'ece4acf3-5dd3-47b9-9f08-99c0d6203cc7'::uuid,
           w."StatusId", w."IsDeleted", w."IsClosed", w."TypeId",
           false, NULL::boolean, NULL::integer,
           jsonb_build_object(
               'is_registration_required', w."IsRegistrationRequired",
               'is_password_required', w."IsPasswordRequired",
               'is_moderation_required', w."IsModerationRequired",
               'starts_at', w."StartsAt", 'ends_at', w."EndsAt",
               'completed_at', w."CompletedAt",
               'state_id', w."StateId", 'start_type', w."StartType"
           )
    FROM public."Webinars" w
    UNION ALL
    SELECT 'podcasts', p."Id", '142c23e2-bf71-4a73-b12e-6b1b5e4d47cc'::uuid,
           p."StatusId", p."IsDeleted", p."IsClosed", p."TypeId",
           false, NULL::boolean, p."Cost", '{}'::jsonb
    FROM public."Podcasts" p
    UNION ALL
    -- Documents.TypeId describes a document format, not access.
    SELECT 'documents', d."Id", 'da1ad865-8605-4ab1-9f6c-4489a26fbc35'::uuid,
           d."StatusId", d."IsDeleted", false, NULL::uuid,
           false, NULL::boolean, NULL::integer, '{}'::jsonb
    FROM public."Documents" d
    UNION ALL
    SELECT 'glossary', g."Id", NULL::uuid,
           g."StatusId", g."IsDeleted", false, NULL::uuid,
           false, NULL::boolean, NULL::integer, '{}'::jsonb
    FROM public."Glossary" g
    UNION ALL
    -- Calculators and CalculatorPages overlap: use only the page entity.
    SELECT 'calculators', c."Id", NULL::uuid,
           c."StatusId", c."IsDeleted", false, NULL::uuid,
           false, NULL::boolean, NULL::integer, '{}'::jsonb
    FROM public."CalculatorPages" c
), settings AS (
    -- There is no unique constraint on this polymorphic pair in the dump.
    -- Keep one output row per material; flag duplicates below.
    SELECT DISTINCT ON (s."EntityTypeId", s."EntityId")
           s.*,
           count(*) OVER (
               PARTITION BY s."EntityTypeId", s."EntityId"
           ) AS settings_count
    FROM public."ContentSettings" s
    ORDER BY s."EntityTypeId", s."EntityId",
             s."Modified" DESC NULLS LAST,
             s."Created" DESC NULLS LAST, s."Id"
), subscription_tariffs AS (
    SELECT t."SubscriptionId",
           jsonb_agg(jsonb_build_object(
               'tariff_id', t."Id", 'title', t."Title",
               'cost_raw', t."Cost", 'discount_cost_raw', t."DiscountCost",
               'recurrence_raw', t."Recurrence",
               'recurrence_value_raw', t."RecurrenceValue",
               'is_main', t."IsMain", 'url', t."Url"
           ) ORDER BY t."IsMain" DESC, t."Id") AS tariffs
    FROM public."SubscriptionTariffs" t
    GROUP BY t."SubscriptionId"
), subscription_links AS (
    SELECT 'courses'::text AS source_code,
           l."CourseId" AS source_id, l."SubscriptionId" AS subscription_id
    FROM public."CourseSubscriptions" l
    UNION ALL
    SELECT 'podcasts', l."PodcastId", l."SubscriptionId"
    FROM public."PodcastSubscriptions" l
), subscriptions AS (
    SELECT l.source_code, l.source_id,
           jsonb_agg(jsonb_build_object(
               'subscription_id', s."Id", 'title', s."Title", 'url', s."Url",
               'is_deleted', s."IsDeleted",
               'tariffs', coalesce(t.tariffs, '[]'::jsonb)
           ) ORDER BY s."Id") AS subscription_options
    FROM subscription_links l
    JOIN public."Subscription" s ON s."Id" = l.subscription_id
    LEFT JOIN subscription_tariffs t ON t."SubscriptionId" = s."Id"
    GROUP BY l.source_code, l.source_id
), course_tariffs AS (
    SELECT t."CourseId",
           jsonb_agg(jsonb_build_object(
               'tariff_id', t."Id", 'title', t."Title",
               'cost_raw', t."Cost", 'is_main', t."IsMain",
               'description', t."Description", 'label', t."Label"
           ) ORDER BY t."IsMain" DESC, t."Id") AS tariffs
    FROM public."CourseTariffBindings" t
    GROUP BY t."CourseId"
), facts AS (
    SELECT b.*,
           b.source_code || ':' || b.source_id::text AS material_id,
           s."StatusId" AS settings_status_id,
           s."TypeId" AS settings_access_type_id,
           coalesce(s.settings_count, 0) AS settings_count,
           b.source_is_deleted OR coalesce(s."IsDeleted", false) AS is_deleted,
           -- Published is a status, not a non-null date (documents have no date).
           coalesce(
               b.source_status_id = '61f12dbc-3cd4-4c14-b64b-1709548b904e'::uuid
               AND (s."Id" IS NULL OR
                    s."StatusId" = '61f12dbc-3cd4-4c14-b64b-1709548b904e'::uuid),
               false
           ) AS is_published,
           (s."Id" IS NOT NULL AND
               b.source_status_id IS DISTINCT FROM s."StatusId") AS status_conflict,
           (b.source_access_type_id IS NOT NULL AND s."TypeId" IS NOT NULL AND
               b.source_access_type_id <> s."TypeId") AS access_type_conflict,
           coalesce(s."TypeId", b.source_access_type_id,
               CASE WHEN b.source_code IN ('documents', 'glossary', 'calculators')
                    THEN 'ed085df2-b9bf-43fc-9a29-e2140346e333'::uuid END
           ) AS resolved_access_type_id,
           coalesce((b.access_details->>'is_registration_required')::boolean,
                    false) AS is_registration_required,
           coalesce((b.access_details->>'is_password_required')::boolean,
                    false) AS is_password_required,
           coalesce((b.access_details->>'is_moderation_required')::boolean,
                    false) AS is_moderation_required,
           coalesce(su.subscription_options, '[]'::jsonb) AS subscription_options,
           coalesce(ct.tariffs, '[]'::jsonb) AS course_tariffs
    FROM base b
    LEFT JOIN settings s ON s."EntityTypeId" = b.entity_type_id
                        AND s."EntityId" = b.source_id
    LEFT JOIN subscriptions su ON su.source_code = b.source_code
                              AND su.source_id = b.source_id
    LEFT JOIN course_tariffs ct ON b.source_code = 'courses'
                               AND ct."CourseId" = b.source_id
), classified AS (
    SELECT f.*, t."Title" AS access_type_title,
           CASE
               WHEN f.access_type_conflict OR f.settings_count > 1
                    OR t."Id" IS NULL OR t."IsDeleted" THEN 'unknown'
               WHEN t."Id" = 'ed085df2-b9bf-43fc-9a29-e2140346e333'::uuid THEN 'open'
               WHEN t."Id" = '1069fd62-8920-417b-b6c1-1bfb7c3f57fb'::uuid THEN 'subscription'
               WHEN t."Id" = '9cda1148-8db6-4d29-98fc-6d67ea538fff'::uuid THEN 'paid'
               WHEN t."Id" = '50c186e6-14c2-4446-81c5-5263fd5b3362'::uuid THEN 'closed'
               ELSE 'unknown'
           END AS access_type
    FROM facts f
    LEFT JOIN public."CourseTypes" t ON t."Id" = f.resolved_access_type_id
), policy AS (
    SELECT c.*,
           -- Conservative public catalogue policy. Flag semantics need confirmation.
           (c.is_published AND NOT c.is_deleted AND NOT c.is_closed
            AND c.is_public IS DISTINCT FROM false
            AND c.settings_count <= 1 AND NOT c.status_conflict
            AND c.access_type IN ('open', 'paid', 'subscription')) AS is_catalog_candidate
    FROM classified c
)
SELECT material_id, source_code, source_id,
       source_status_id, settings_status_id,
       is_published, is_deleted, is_closed,
       access_type, access_type_title,
       source_access_type_id, settings_access_type_id,
       access_type_conflict, status_conflict, settings_count,
       has_trial, is_public,
       is_registration_required, is_password_required, is_moderation_required,
       direct_cost_raw, subscription_options, course_tariffs, access_details,
       is_catalog_candidate,
       -- This is NOT can_access(user_id). Identity and entitlements are absent.
       (is_catalog_candidate AND access_type = 'open'
        AND NOT is_registration_required
        AND NOT is_password_required
        AND NOT is_moderation_required) AS is_open_access_candidate
FROM policy;
