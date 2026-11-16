CREATE SCHEMA IF NOT EXISTS reco;

CREATE TABLE IF NOT EXISTS reco.user_taxonomy_expertise (
    user_id UUID NOT NULL,

    taxonomy_type VARCHAR(10) NOT NULL
        CHECK (taxonomy_type IN ('topic', 'tag')),

    taxonomy_id UUID NOT NULL,

    completed_course_count INTEGER NOT NULL
        CHECK (completed_course_count >= 0),
    
    expertise_score DOUBLE PRECISION
        CHECK (expertise_score BETWEEN 0 AND 1),
    
    expertise_flag SMALLINT NOT NULL DEFAULT 0
        CHECK (expertise_flag IN (-1, 0, 1)),
    
    PRIMARY KEY (
        user_id,
        taxonomy_type,
        taxonomy_id
    )
);
