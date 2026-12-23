-- Requires the article and Django auth_user tables.
-- Existing articles retain NULL for any newly added columns.
ALTER TABLE article
    ADD COLUMN IF NOT EXISTS "addedByUserID" INTEGER
        REFERENCES auth_user (id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS "classifiedByUserID" INTEGER
        REFERENCES auth_user (id) ON DELETE SET NULL;
