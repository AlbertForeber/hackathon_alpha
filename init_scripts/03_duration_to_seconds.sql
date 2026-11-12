-- Duration text -> whole seconds; NULL means missing, unsupported or invalid.
-- Supports Russian hours/minutes/seconds, decimal comma/dot, abbreviations,
-- NBSP/narrow NBSP and a leading ~ or approximately sign.
-- Approximate durations remain estimates; the numeric result omits that flag.
-- No source values are updated. Requires an existing app schema.
CREATE OR REPLACE FUNCTION reco.duration_to_seconds(p_duration text)
RETURNS integer
LANGUAGE plpgsql
IMMUTABLE
STRICT
PARALLEL SAFE
SET search_path = pg_catalog
AS $duration$
DECLARE
    v_text text;
    v_parts text[];
    v_seconds numeric;
BEGIN
    -- Duration is a short label, not an arbitrary text document.
    IF length(p_duration) > 256 THEN
        RETURN NULL;
    END IF;

    v_text := lower(translate(p_duration, chr(160) || chr(8239), '  '));
    v_text := btrim(regexp_replace(v_text, '[[:space:]]+', ' ', 'g'));
    v_text := regexp_replace(v_text, '^[~≈][[:space:]]*', '');

    -- Anchors require the entire label to match, in h/m/s order.
    -- Only the three numbers are capturing groups.
    v_parts := regexp_match(
        v_text,
        '^(?:([0-9]+(?:[.,][0-9]+)?)[[:space:]]*(?:час(?:а|ов)?|ч[.]?)[[:space:]]*)?'
        '(?:([0-9]+(?:[.,][0-9]+)?)[[:space:]]*(?:минут(?:а|ы)?|мин[.]?)[[:space:]]*)?'
        '(?:([0-9]+(?:[.,][0-9]+)?)[[:space:]]*(?:секунд(?:а|ы)?|сек[.]?|с[.]?)[[:space:]]*)?$'
    );

    IF v_parts IS NULL
       OR (v_parts[1] IS NULL AND v_parts[2] IS NULL AND v_parts[3] IS NULL) THEN
        RETURN NULL;
    END IF;

    v_seconds :=
        coalesce(replace(v_parts[1], ',', '.')::numeric, 0) * 3600
        + coalesce(replace(v_parts[2], ',', '.')::numeric, 0) * 60
        + coalesce(replace(v_parts[3], ',', '.')::numeric, 0);

    v_seconds := round(v_seconds);
    IF v_seconds > 2147483647 THEN
        RETURN NULL;
    END IF;
    RETURN v_seconds::integer;
END;
$duration$;

COMMENT ON FUNCTION reco.duration_to_seconds(text) IS
'Russian duration label to integer seconds, rounded to nearest second. '
'NULL/blank/invalid/unsupported/overflow returns NULL. '
'Accepts leading ~ or approximately sign as an estimate; does not preserve that flag. '
'Bare numbers, clock notation, ranges and keyboard-layout typos are unsupported.';
