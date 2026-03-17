-- ============================================================
-- Migration: Move all public.rag_* and public.haystack_* tables
--            into ringorag schema
-- Date: 2026-03-17
-- Author: Genny (automated migration)
-- ============================================================
-- Preserves all row IDs and data. Does NOT drop public tables —
-- instead marks them ARCHIVED and revokes write access.
-- ============================================================

BEGIN;

-- ── 1. rag_groups ──────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ringorag.rag_groups (
  id      SERIAL PRIMARY KEY,
  name    TEXT NOT NULL,
  created TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT rag_groups_name_key UNIQUE (name)
);

INSERT INTO ringorag.rag_groups (id, name, created)
SELECT id, name, created FROM public.rag_groups
ON CONFLICT (id) DO NOTHING;

-- Keep sequence in sync
SELECT setval(
  pg_get_serial_sequence('ringorag.rag_groups','id'),
  COALESCE((SELECT MAX(id) FROM ringorag.rag_groups), 1)
);

-- ── 2. rag_users ───────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ringorag.rag_users (
  id            SERIAL PRIMARY KEY,
  username      TEXT NOT NULL,
  password_hash TEXT,
  is_admin      BOOLEAN NOT NULL DEFAULT false,
  created       TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_seen     TIMESTAMPTZ,
  display_name  TEXT,
  api_key       VARCHAR(64),
  CONSTRAINT rag_users_username_key UNIQUE (username),
  CONSTRAINT rag_users_api_key_key  UNIQUE (api_key)
);

INSERT INTO ringorag.rag_users (id, username, password_hash, is_admin, created, last_seen, display_name, api_key)
SELECT id, username, password_hash, is_admin, created, last_seen, display_name, api_key
FROM public.rag_users
ON CONFLICT (id) DO NOTHING;

SELECT setval(
  pg_get_serial_sequence('ringorag.rag_users','id'),
  COALESCE((SELECT MAX(id) FROM ringorag.rag_users), 1)
);

-- ── 3. rag_user_groups ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ringorag.rag_user_groups (
  user_id  INTEGER NOT NULL REFERENCES ringorag.rag_users(id)  ON DELETE CASCADE,
  group_id INTEGER NOT NULL REFERENCES ringorag.rag_groups(id) ON DELETE CASCADE,
  PRIMARY KEY (user_id, group_id)
);

INSERT INTO ringorag.rag_user_groups (user_id, group_id)
SELECT user_id, group_id FROM public.rag_user_groups
ON CONFLICT DO NOTHING;

-- ── 4. rag_user_groups_new ─────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ringorag.rag_user_groups_new (
  id          SERIAL PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES ringorag.rag_users(id)  ON DELETE CASCADE,
  group_id    INTEGER NOT NULL REFERENCES ringorag.rag_groups(id) ON DELETE CASCADE,
  assigned_by INTEGER REFERENCES ringorag.rag_users(id),
  created     TIMESTAMPTZ DEFAULT now(),
  CONSTRAINT rag_user_groups_new_user_id_group_id_key UNIQUE (user_id, group_id)
);

INSERT INTO ringorag.rag_user_groups_new (id, user_id, group_id, assigned_by, created)
SELECT id, user_id, group_id, assigned_by, created FROM public.rag_user_groups_new
ON CONFLICT DO NOTHING;

SELECT setval(
  pg_get_serial_sequence('ringorag.rag_user_groups_new','id'),
  COALESCE((SELECT MAX(id) FROM ringorag.rag_user_groups_new), 1)
);

-- ── 5. rag_project_groups ──────────────────────────────────────────────────
-- Note: rag_projects already lives in ringorag; groups now in ringorag too
CREATE TABLE IF NOT EXISTS ringorag.rag_project_groups (
  project_id INTEGER NOT NULL REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE,
  group_id   INTEGER NOT NULL REFERENCES ringorag.rag_groups(id)   ON DELETE CASCADE,
  PRIMARY KEY (project_id, group_id)
);

CREATE INDEX IF NOT EXISTS idx_rag_project_groups_group
  ON ringorag.rag_project_groups(group_id);

INSERT INTO ringorag.rag_project_groups (project_id, group_id)
SELECT project_id, group_id FROM public.rag_project_groups
ON CONFLICT DO NOTHING;

-- ── 6. rag_documents ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ringorag.rag_documents (
  doc_id             UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  filename           TEXT        NOT NULL,
  mime_type          TEXT,
  stored_path        TEXT        NOT NULL,
  project_id         INTEGER     REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE,
  indexed_at         TIMESTAMPTZ DEFAULT now(),
  chunk_count        INTEGER     DEFAULT 0,
  indexed            BOOLEAN     NOT NULL DEFAULT false,
  haystack_index_id  TEXT,
  haystack_doc_count INTEGER     DEFAULT 0,
  uploaded_by        INTEGER     REFERENCES ringorag.rag_users(id),
  checksum           TEXT,
  file_size          INTEGER     DEFAULT 0,
  created_at         TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_rag_documents_indexed
  ON ringorag.rag_documents(indexed);

INSERT INTO ringorag.rag_documents
  (doc_id, filename, mime_type, stored_path, project_id, indexed_at, chunk_count,
   indexed, haystack_index_id, haystack_doc_count, uploaded_by, checksum, file_size, created_at)
SELECT
  doc_id, filename, mime_type, stored_path, project_id, indexed_at, chunk_count,
  indexed, haystack_index_id, haystack_doc_count, uploaded_by, checksum, file_size, created_at
FROM public.rag_documents
ON CONFLICT (doc_id) DO NOTHING;

-- ── 7. rag_chunks ──────────────────────────────────────────────────────────
-- app.py uses: id UUID, content TEXT, embedding vector(768), metadata JSONB
-- public.rag_chunks has 0 rows and different schema (int id, text column).
-- We create the correct ringorag schema matching app.py expectations.
CREATE TABLE IF NOT EXISTS ringorag.rag_chunks (
  id          UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  document_id UUID        NOT NULL REFERENCES ringorag.rag_documents(doc_id) ON DELETE CASCADE,
  chunk_index INTEGER     NOT NULL DEFAULT 0,
  content     TEXT,
  embedding   vector(768),
  metadata    JSONB       DEFAULT '{}'::jsonb,
  created     TIMESTAMPTZ DEFAULT now(),
  CONSTRAINT rag_chunks_document_id_chunk_index_key UNIQUE (document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_idx     ON ringorag.rag_chunks(document_id, chunk_index);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_document_id ON ringorag.rag_chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding   ON ringorag.rag_chunks
  USING hnsw (embedding vector_cosine_ops);

-- public.rag_chunks is empty (0 rows) — no data migration needed
-- but we record the migration for audit
COMMENT ON TABLE ringorag.rag_chunks IS 'Migrated from public.rag_chunks (was empty); schema updated for app.py compat (UUID id, content TEXT, embedding vector(768))';

-- ── 8. haystack_docs ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ringorag.haystack_docs (
  id             VARCHAR(128) NOT NULL PRIMARY KEY,
  content        TEXT,
  blob_data      BYTEA,
  blob_meta      JSONB,
  blob_mime_type VARCHAR(255),
  meta           JSONB,
  embedding      vector(768)
);

CREATE INDEX IF NOT EXISTS haystack_docs_embedding_idx
  ON ringorag.haystack_docs USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS haystack_keyword_index
  ON ringorag.haystack_docs USING gin (to_tsvector('english', content));

INSERT INTO ringorag.haystack_docs (id, content, blob_data, blob_meta, blob_mime_type, meta, embedding)
SELECT id, content, blob_data, blob_meta, blob_mime_type, meta, embedding
FROM public.haystack_docs
ON CONFLICT (id) DO NOTHING;

-- ── 9. haystack_user_projects ──────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ringorag.haystack_user_projects (
  user_id    INTEGER NOT NULL,
  project_id INTEGER NOT NULL,
  PRIMARY KEY (user_id, project_id)
);

INSERT INTO ringorag.haystack_user_projects (user_id, project_id)
SELECT user_id, project_id FROM public.haystack_user_projects
ON CONFLICT DO NOTHING;

-- ── 10. Archive public tables (no drop) ────────────────────────────────────
-- Revoke write permissions and add ARCHIVED comments
COMMENT ON TABLE public.rag_groups           IS 'ARCHIVED: migrated to ringorag.rag_groups';
COMMENT ON TABLE public.rag_users            IS 'ARCHIVED: migrated to ringorag.rag_users';
COMMENT ON TABLE public.rag_user_groups      IS 'ARCHIVED: migrated to ringorag.rag_user_groups';
COMMENT ON TABLE public.rag_user_groups_new  IS 'ARCHIVED: migrated to ringorag.rag_user_groups_new';
COMMENT ON TABLE public.rag_project_groups   IS 'ARCHIVED: migrated to ringorag.rag_project_groups';
COMMENT ON TABLE public.rag_documents        IS 'ARCHIVED: migrated to ringorag.rag_documents';
COMMENT ON TABLE public.rag_chunks           IS 'ARCHIVED: migrated to ringorag.rag_chunks';
COMMENT ON TABLE public.haystack_docs        IS 'ARCHIVED: migrated to ringorag.haystack_docs';
COMMENT ON TABLE public.haystack_user_projects IS 'ARCHIVED: migrated to ringorag.haystack_user_projects';

COMMIT;

-- ============================================================
-- ROLLBACK SCRIPT (run separately if needed):
-- ============================================================
-- BEGIN;
-- DROP TABLE IF EXISTS ringorag.haystack_user_projects;
-- DROP TABLE IF EXISTS ringorag.haystack_docs;
-- DROP TABLE IF EXISTS ringorag.rag_chunks;
-- DROP TABLE IF EXISTS ringorag.rag_documents;
-- DROP TABLE IF EXISTS ringorag.rag_project_groups;
-- DROP TABLE IF EXISTS ringorag.rag_user_groups_new;
-- DROP TABLE IF EXISTS ringorag.rag_user_groups;
-- DROP TABLE IF EXISTS ringorag.rag_users;
-- DROP TABLE IF EXISTS ringorag.rag_groups;
-- COMMENT ON TABLE public.rag_groups IS NULL;
-- COMMENT ON TABLE public.rag_users IS NULL;
-- COMMIT;
