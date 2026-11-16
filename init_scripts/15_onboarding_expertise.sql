-- Для существующей БД этот файл нужно выполнить отдельно (см. README).
-- Анкета не подтверждает прохождение курсов, поэтому допустим нулевой счётчик.
BEGIN;

ALTER TABLE reco.user_taxonomy_expertise
    DROP CONSTRAINT IF EXISTS user_taxonomy_expertise_completed_course_count_check;

ALTER TABLE reco.user_taxonomy_expertise
    ADD CONSTRAINT user_taxonomy_expertise_completed_course_count_check
    CHECK (completed_course_count >= 0);

COMMIT;
