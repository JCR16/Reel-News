-- Requires the story_revision and Django auth_user tables.
-- Existing revisions retain NULL for any newly added columns.
ALTER TABLE story_revision
    ADD COLUMN IF NOT EXISTS "createdByUserID" INTEGER
        REFERENCES auth_user (id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS "generationModel" TEXT,
    ADD COLUMN IF NOT EXISTS "reviewedByUserID" INTEGER
        REFERENCES auth_user (id) ON DELETE SET NULL;
