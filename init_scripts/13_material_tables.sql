CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS reco;

CREATE TABLE IF NOT EXISTS reco.materials (
    material_id text PRIMARY KEY,
    source_type text NOT NULL,
    source_id uuid NOT NULL,

    title text NOT NULL,
    description text,
    target_audience_text text,
    target_text text,

    topics jsonb,
    tags jsonb,
    industry_labels jsonb,
    audience_labels jsonb,

    duration_minutes integer,

    url text,
    authors jsonb,
    outline jsonb,
    related_materials jsonb,

    quality_flags jsonb,

    embedding_text text,
    -- Set a fixed dimension once the embedding model is selected.
    embedding vector,
    embedding_model text,
    preparation_version text,
    text_hash text,

    UNIQUE (source_type, source_id)
);

CREATE INDEX IF NOT EXISTS materials_type_duration_idx
    ON reco.materials (source_type, duration_minutes);

 
CREATE TABLE IF NOT EXISTS reco.material_fragments (

    material_id text NOT NULL
        REFERENCES reco.materials (material_id),


    fragment_order integer NOT NULL
        CHECK (fragment_order >= 0),

 
    text text NOT NULL
        CHECK (btrim(text) <> ''),

    embedding vector,
    embedding_model text,

    preparation_version text NOT NULL,

    
    text_hash text NOT NULL,

    source_refs jsonb NOT NULL
        CHECK (jsonb_typeof(source_refs) = 'array'),

    PRIMARY KEY (material_id, fragment_order)
);

CREATE INDEX IF NOT EXISTS material_fragment_material_order_idx
    ON reco.material_fragments (material_id, fragment_order);
