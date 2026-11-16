CREATE EXTENSION IF NOT EXISTS vector;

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
    embedding vector(1024),
    embedding_model text,
    preparation_version text,
    text_hash text,

    complexity_score DOUBLE PRECISION CHECK (complexity_score BETWEEN 0 AND 1),

    UNIQUE (source_type, source_id)
);

CREATE INDEX IF NOT EXISTS materials_type_duration_idx
    ON reco.materials (source_type, duration_minutes);

CREATE INDEX IF NOT EXISTS material_embedding_idx
ON reco.materials
USING hnsw (embedding vector_cosine_ops);


CREATE TABLE IF NOT EXISTS reco.material_fragments (

    material_id text NOT NULL
        REFERENCES reco.materials (material_id),


    fragment_order integer NOT NULL
        CHECK (fragment_order >= 0),

 
    text text NOT NULL
        CHECK (btrim(text) <> ''),

    embedding vector(1024),
    embedding_model text,

    preparation_version text NOT NULL,

    
    text_hash text NOT NULL,

    source_refs jsonb NOT NULL
        CHECK (jsonb_typeof(source_refs) = 'array'),

    PRIMARY KEY (material_id, fragment_order)
);

CREATE INDEX IF NOT EXISTS material_fragment_material_order_idx
    ON reco.material_fragments (material_id, fragment_order);

CREATE INDEX IF NOT EXISTS material_fragment_embedding_idx
ON reco.material_fragments
USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS reco.material_update_log(
    id BIGINT PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    source_type VARCHAR(50) NOT NULL CHECK 
        (source_type IN ('articles', 'glossary', 'documents', 'calculators', 'webinars', 'podcasts', 'courses')),
    n_updated BIGINT NOT NULL CHECK (n_updated >= 0)
);

CREATE INDEX material_update_log_created_at_idx ON reco.material_update_log(source_type, created_at);