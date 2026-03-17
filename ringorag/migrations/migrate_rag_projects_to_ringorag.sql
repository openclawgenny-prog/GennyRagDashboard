-- ============================================================================
-- Migration: Move rag_projects from public schema to ringorag schema
-- Created: 2026-03-17
-- Purpose: Centralise rag_projects in ringorag schema; keep public.rag_projects
--          as a read-only archive (no FKs pointing to it, no writes from code).
--
-- Steps:
--   1. Create ringorag.rag_projects (if missing) with same structure
--   2. Copy all rows from public.rag_projects → ringorag.rag_projects
--   3. Update FK constraints on ringorag tables to point to ringorag.rag_projects
--   4. Revoke write privileges on public.rag_projects (archive)
--
-- ROLLBACK: See bottom of file.
-- ============================================================================

BEGIN;

-- ── Step 0: Backup snapshot (informational) ──────────────────────────────────
-- public.rag_projects had 11 rows at migration time (ids 2,5,6,7,8,9,10,11,12,13,14)
-- A pg_dump backup should be taken before running this script.

-- ── Step 1: Create ringorag.rag_projects ─────────────────────────────────────
CREATE TABLE IF NOT EXISTS ringorag.rag_projects (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    description TEXT,
    created     TIMESTAMPTZ DEFAULT NOW(),
    domains     TEXT[] DEFAULT '{}',
    description_embedding VECTOR(768)
);

-- Sync the sequence to match public.rag_projects max id so IDs don't collide
SELECT setval(
    pg_get_serial_sequence('ringorag.rag_projects', 'id'),
    GREATEST((SELECT MAX(id) FROM public.rag_projects), 1),
    true
);

-- ── Step 2: Copy rows from public → ringorag (INSERT … ON CONFLICT DO NOTHING) ──
INSERT INTO ringorag.rag_projects (id, name, description, created, domains, description_embedding)
SELECT id, name, description, created, domains, description_embedding
FROM public.rag_projects
ON CONFLICT (id) DO UPDATE SET
    name                  = EXCLUDED.name,
    description           = EXCLUDED.description,
    created               = EXCLUDED.created,
    domains               = EXCLUDED.domains,
    description_embedding = EXCLUDED.description_embedding;

-- ── Step 3: Re-point FK constraints on ringorag tables ───────────────────────

-- 3a. ringorag.stakeholder_projects.project_id → ringorag.rag_projects.id
ALTER TABLE ringorag.stakeholder_projects
    DROP CONSTRAINT IF EXISTS stakeholder_projects_project_id_fkey;
ALTER TABLE ringorag.stakeholder_projects
    ADD CONSTRAINT stakeholder_projects_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE;

-- 3b. ringorag.pending_classification.resolved_project_id → ringorag.rag_projects.id
ALTER TABLE ringorag.pending_classification
    DROP CONSTRAINT IF EXISTS pending_classification_resolved_project_id_fkey;
ALTER TABLE ringorag.pending_classification
    ADD CONSTRAINT pending_classification_resolved_project_id_fkey
    FOREIGN KEY (resolved_project_id) REFERENCES ringorag.rag_projects(id) ON DELETE SET NULL;

-- 3c. ringorag.source_file_projects.project_id → ringorag.rag_projects.id
ALTER TABLE ringorag.source_file_projects
    DROP CONSTRAINT IF EXISTS source_file_projects_project_id_fkey;
ALTER TABLE ringorag.source_file_projects
    ADD CONSTRAINT source_file_projects_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE;

-- 3d. public.rag_project_groups.project_id → ringorag.rag_projects.id
ALTER TABLE public.rag_project_groups
    DROP CONSTRAINT IF EXISTS rag_project_groups_project_id_fkey;
ALTER TABLE public.rag_project_groups
    ADD CONSTRAINT rag_project_groups_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE;

-- 3e. public.rag_documents.project_id → ringorag.rag_projects.id
ALTER TABLE public.rag_documents
    DROP CONSTRAINT IF EXISTS rag_documents_project_id_fkey;
ALTER TABLE public.rag_documents
    ADD CONSTRAINT rag_documents_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE;

-- ── Step 4: Revoke write privileges on public.rag_projects (archive) ─────────
-- We keep the table as a read-only archive. Revoke INSERT/UPDATE/DELETE from
-- the app user so no code accidentally writes to it.
REVOKE INSERT, UPDATE, DELETE ON public.rag_projects FROM andrei;

-- Add a comment to mark it as archived
COMMENT ON TABLE public.rag_projects IS 'ARCHIVED: migrated to ringorag.rag_projects on 2026-03-17. Read-only.';

COMMIT;

-- ============================================================================
-- ROLLBACK STEPS (run manually if needed)
-- ============================================================================
-- BEGIN;
--
-- -- Re-grant write access to public.rag_projects
-- GRANT INSERT, UPDATE, DELETE ON public.rag_projects TO andrei;
-- COMMENT ON TABLE public.rag_projects IS NULL;
--
-- -- Revert FK on ringorag.stakeholder_projects
-- ALTER TABLE ringorag.stakeholder_projects
--     DROP CONSTRAINT IF EXISTS stakeholder_projects_project_id_fkey;
-- ALTER TABLE ringorag.stakeholder_projects
--     ADD CONSTRAINT stakeholder_projects_project_id_fkey
--     FOREIGN KEY (project_id) REFERENCES public.rag_projects(id) ON DELETE CASCADE;
--
-- -- Revert FK on ringorag.pending_classification
-- ALTER TABLE ringorag.pending_classification
--     DROP CONSTRAINT IF EXISTS pending_classification_resolved_project_id_fkey;
-- ALTER TABLE ringorag.pending_classification
--     ADD CONSTRAINT pending_classification_resolved_project_id_fkey
--     FOREIGN KEY (resolved_project_id) REFERENCES public.rag_projects(id) ON DELETE SET NULL;
--
-- -- Revert FK on ringorag.source_file_projects
-- ALTER TABLE ringorag.source_file_projects
--     DROP CONSTRAINT IF EXISTS source_file_projects_project_id_fkey;
-- ALTER TABLE ringorag.source_file_projects
--     ADD CONSTRAINT source_file_projects_project_id_fkey
--     FOREIGN KEY (project_id) REFERENCES public.rag_projects(id) ON DELETE CASCADE;
--
-- -- Drop ringorag.rag_projects (only if you want to fully undo)
-- DROP TABLE IF EXISTS ringorag.rag_projects;
--
-- COMMIT;
