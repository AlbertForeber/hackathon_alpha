CREATE TABLE IF NOT EXISTS reco.material_update_log(
    id BIGINT PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    source_type VARCHAR(50) NOT NULL CHECK 
        (source_type IN ('articles', 'glossary', 'documents', 'calculators', 'webinars', 'podcasts', 'courses')),
    n_updated BIGINT NOT NULL CHECK (n_updated >= 0)
);

CREATE INDEX material_update_log_created_at_idx ON reco.material_update_log(source_type, created_at);