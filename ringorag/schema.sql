-- Ringorag Postgres Schema
-- Database: vectordb
-- User: andrei
-- Extensions: pgvector (for vector similarity search)

-- Enable pgvector extension (if not already enabled)
CREATE EXTENSION IF NOT EXISTS vector;

-- Create ringorag schema for Ringorag-owned tables
CREATE SCHEMA IF NOT EXISTS ringorag;

-- ============================================================
-- PROJECT REGISTRY (owned by RAG Dashboard)
-- ============================================================
-- Projects are defined in ringorag.rag_projects (managed via RAG Dashboard UI).
-- Ringorag reads projects from there — never creates or deletes them.
-- We extend it with description_embedding for classification.

-- Extend ringorag.rag_projects with embedding column (idempotent)
ALTER TABLE ringorag.rag_projects ADD COLUMN IF NOT EXISTS description_embedding vector(384);

-- doc_count is intentionally NOT stored — derive it at query time:
-- SELECT p.id, p.name,
--   (SELECT COUNT(*) FROM ringorag.source_files sf WHERE sf.project_id = p.id) AS file_count,
--   (SELECT COUNT(*) FROM ringorag.tasks t WHERE t.project_id = p.id) AS task_count,
--   (SELECT COUNT(*) FROM ringorag.events e WHERE e.project_id = p.id) AS event_count
-- FROM ringorag.rag_projects p;

-- Vector index for cosine similarity classification
CREATE INDEX IF NOT EXISTS idx_rag_projects_embedding
  ON ringorag.rag_projects USING ivfflat (description_embedding vector_cosine_ops) WITH (lists = 10);

-- ============================================================
-- STAKEHOLDERS (Ringorag-owned)
-- People/organizations involved in projects.
-- Used to help classify incoming information to the right project.
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.stakeholders (
  id SERIAL PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  role VARCHAR(255),                        -- e.g. "Product Owner", "Client", "Developer"
  email VARCHAR(255),
  telegram VARCHAR(100),
  phone VARCHAR(50),
  organization VARCHAR(255),
  notes TEXT,                               -- freeform extra context
  name_embedding vector(384),              -- embedding of name+role+notes for fuzzy person matching
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_stakeholders_name      ON ringorag.stakeholders(name);
CREATE INDEX IF NOT EXISTS idx_stakeholders_email     ON ringorag.stakeholders(email);
CREATE INDEX IF NOT EXISTS idx_stakeholders_embedding ON ringorag.stakeholders
  USING ivfflat (name_embedding vector_cosine_ops) WITH (lists = 10);

-- ============================================================
-- STAKEHOLDER <-> PROJECT MAPPING
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.stakeholder_projects (
  stakeholder_id INTEGER NOT NULL REFERENCES ringorag.stakeholders(id) ON DELETE CASCADE,
  project_id     INTEGER NOT NULL REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE,
  relationship   VARCHAR(100),              -- e.g. "owner", "client", "contributor"
  PRIMARY KEY (stakeholder_id, project_id)
);

CREATE INDEX IF NOT EXISTS idx_sp_project     ON ringorag.stakeholder_projects(project_id);
CREATE INDEX IF NOT EXISTS idx_sp_stakeholder ON ringorag.stakeholder_projects(stakeholder_id);

-- ============================================================
-- PENDING CLASSIFICATION QUEUE
-- Incoming items that could not be confidently assigned to a project.
-- Agent parks them here and asks the user for help.
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.pending_classification (
  id SERIAL PRIMARY KEY,
  raw_text TEXT NOT NULL,                   -- original input
  source_channel VARCHAR(100),              -- where it came from
  haystack_doc_id VARCHAR(255),             -- already indexed in Haystack under ToBeClassified
  top_candidates JSONB,                     -- [{project_id, name, similarity_score}, ...]
  agent_question TEXT,                      -- the question Ringorag asked the user
  user_explanation TEXT,                    -- user's reply explaining the right project
  resolved_project_id INTEGER REFERENCES ringorag.rag_projects(id),
  status VARCHAR(50) DEFAULT 'pending',     -- pending, resolved, dismissed
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  resolved_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_pending_status ON ringorag.pending_classification(status);

-- ============================================================
-- TASKS (Ringorag-owned)
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.tasks (
  id SERIAL PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE,
  title VARCHAR(255) NOT NULL,
  owner_id INTEGER REFERENCES ringorag.stakeholders(id) ON DELETE SET NULL,  -- FK to stakeholders; NULL if unassigned
  deadline TIMESTAMP,
  priority VARCHAR(50) DEFAULT 'medium',   -- high, medium, low
  status VARCHAR(50) DEFAULT 'todo',        -- todo, in-progress, done, blocked
  source_channel VARCHAR(100),              -- slack, email, calendar, manual, etc.
  raw_text TEXT,
  haystack_doc_id VARCHAR(255),
  source_file_id INTEGER REFERENCES ringorag.source_files(id) ON DELETE SET NULL,
  content_embedding vector(384),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- EVENTS (Ringorag-owned)
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.events (
  id SERIAL PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE,
  title VARCHAR(255) NOT NULL,
  description TEXT,
  date DATE NOT NULL,
  source VARCHAR(100),
  haystack_doc_id VARCHAR(255),             -- ID of the Haystack document this event was extracted from
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- SOURCE FILES
-- Original documents saved to /mnt/data_disk/data/rag-docs/originals/
-- Meta sidecars saved to /mnt/data_disk/data/rag-docs/meta/<uuid>.json
-- One file can belong to multiple projects via source_file_projects.
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.source_files (
  id SERIAL PRIMARY KEY,
  uuid VARCHAR(36) NOT NULL UNIQUE,         -- UUID prefix used in filename
  original_filename VARCHAR(512),           -- original name before UUID prefix
  file_path VARCHAR(1024) NOT NULL,         -- full path: .../originals/<uuid>_<name>
  meta_path VARCHAR(1024),                  -- full path: .../meta/<uuid>.json
  mime_type VARCHAR(100),                   -- e.g. application/pdf, text/plain
  file_size_bytes BIGINT,
  content_hash VARCHAR(64),                 -- SHA256 of file content for dedup
  source_channel VARCHAR(100),              -- where file came from: upload, email, slack, etc.
  haystack_doc_id VARCHAR(255),             -- Haystack document ID of the indexed content
  ingest_status VARCHAR(50) DEFAULT 'pending',  -- pending, indexed, failed
  ingest_error TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  indexed_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_source_files_uuid   ON ringorag.source_files(uuid);
CREATE INDEX IF NOT EXISTS idx_source_files_hash   ON ringorag.source_files(content_hash);
CREATE INDEX IF NOT EXISTS idx_source_files_status ON ringorag.source_files(ingest_status);

-- ============================================================
-- SOURCE FILE <-> PROJECT MAPPING (many-to-many)
-- One document can be linked to multiple projects.
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.source_file_projects (
  source_file_id INTEGER NOT NULL REFERENCES ringorag.source_files(id) ON DELETE CASCADE,
  project_id     INTEGER NOT NULL REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE,
  added_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  added_by       VARCHAR(255) NOT NULL DEFAULT 'unknown',  -- person name, @telegram_nick, or 'unknown'
  PRIMARY KEY (source_file_id, project_id)
);

CREATE INDEX IF NOT EXISTS idx_sfp_project     ON ringorag.source_file_projects(project_id);
CREATE INDEX IF NOT EXISTS idx_sfp_source_file ON ringorag.source_file_projects(source_file_id);

-- ============================================================
-- EMBEDDINGS LOG (dedup + audit)
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.embeddings_log (
  id SERIAL PRIMARY KEY,
  source_type VARCHAR(50) NOT NULL,  -- task, event, note, stakeholder
  source_id INTEGER NOT NULL,
  content_hash VARCHAR(64),          -- SHA256 for dedup
  embedded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- STAKEHOLDER IDENTITIES
-- Channel-specific identifiers. Used to detect the requester
-- from any inbound channel. Grows over time as Ringorag
-- observes new senders. Ringorag can INSERT/UPDATE, never DELETE.
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.stakeholder_identities (
  id             SERIAL PRIMARY KEY,
  stakeholder_id INTEGER NOT NULL REFERENCES ringorag.stakeholders(id) ON DELETE CASCADE,
  channel        VARCHAR(50)  NOT NULL,    -- telegram | email | whatsapp | discord | slack | signal | webchat | unknown
  identifier     VARCHAR(512) NOT NULL,    -- @handle, email address, phone number, discord user#tag, etc.
  label          VARCHAR(255),             -- optional note, e.g. "work email", "personal telegram"
  confidence     NUMERIC(3,2) DEFAULT 1.0, -- 0.0–1.0; 1.0 = verified/explicit, lower = inferred
  first_seen_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  last_seen_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (channel, identifier)
);

CREATE INDEX IF NOT EXISTS idx_si_stakeholder ON ringorag.stakeholder_identities(stakeholder_id);
CREATE INDEX IF NOT EXISTS idx_si_channel     ON ringorag.stakeholder_identities(channel);
CREATE INDEX IF NOT EXISTS idx_si_identifier  ON ringorag.stakeholder_identities(identifier);

-- ============================================================
-- PERMISSIONS
-- Named action types. Ringorag can INSERT, never DELETE.
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.permissions (
  id          SERIAL PRIMARY KEY,
  code        VARCHAR(100) NOT NULL UNIQUE,   -- e.g. INGEST_DOCUMENT, TASK_CREATE
  category    VARCHAR(100) NOT NULL,          -- Ingestion | Tasks | Events | Stakeholders | Query | Classification | Notifications | Standup | Maintenance | Admin
  description TEXT,
  created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- STAKEHOLDER PERMISSIONS (many-to-many)
-- Ringorag reads this table but NEVER mutates it.
-- Only admins/humans modify this mapping.
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.stakeholder_permissions (
  stakeholder_id INTEGER NOT NULL REFERENCES ringorag.stakeholders(id) ON DELETE CASCADE,
  permission_id  INTEGER NOT NULL REFERENCES ringorag.permissions(id) ON DELETE CASCADE,
  granted_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  granted_by     VARCHAR(255) NOT NULL DEFAULT 'unknown',
  PRIMARY KEY (stakeholder_id, permission_id)
);

CREATE INDEX IF NOT EXISTS idx_sp_perm_stakeholder ON ringorag.stakeholder_permissions(stakeholder_id);
CREATE INDEX IF NOT EXISTS idx_sp_perm_permission  ON ringorag.stakeholder_permissions(permission_id);

-- Seed permission types (idempotent)
INSERT INTO ringorag.permissions (code, category, description) VALUES
  ('INGEST_TEXT',              'Ingestion',      'Ingest raw text (notes, messages, emails)'),
  ('INGEST_FILE',              'Ingestion',      'Ingest a file document into a project'),
  ('TASK_CREATE',              'Tasks',          'Create a task manually or via extraction'),
  ('TASK_UPDATE_STATUS',       'Tasks',          'Update task status (done/blocked/in-progress)'),
  ('TASK_UPDATE_ANY',          'Tasks',          'Update any field of a task'),
  ('TASK_ASSIGN_OWNER',        'Tasks',          'Assign or change the owner of a task'),
  ('EVENT_CREATE',             'Events',         'Create an event or milestone'),
  ('EVENT_UPDATE',             'Events',         'Update or reschedule an event'),
  ('STAKEHOLDER_CREATE',       'Stakeholders',   'Add a new stakeholder'),
  ('STAKEHOLDER_UPDATE',       'Stakeholders',   'Update stakeholder info'),
  ('STAKEHOLDER_RELATE',       'Stakeholders',   'Relate a stakeholder to a project'),
  ('STAKEHOLDER_UNRELATE',     'Stakeholders',   'Remove a stakeholder from a project'),
  ('QUERY_PROJECT',            'Query',          'Query a specific project (summary, status, search)'),
  ('QUERY_CROSS_PROJECT',      'Query',          'Query across all projects'),
  ('CLASSIFY_RESOLVE',         'Classification', 'Resolve a pending classification item'),
  ('CLASSIFY_RECLASSIFY',      'Classification', 'Re-classify an already stored item'),
  ('NOTIFY_BRIEFING',          'Notifications',  'Receive morning briefing'),
  ('NOTIFY_ALERTS',            'Notifications',  'Receive deadline and blocker alerts'),
  ('STANDUP_RECEIVE',          'Standup',        'Receive personalized standup briefing'),
  ('STANDUP_SUBMIT',           'Standup',        'Submit standup update'),
  ('STANDUP_VIEW_SUMMARY',     'Standup',        'View team standup summary'),
  ('STANDUP_FACILITATE',       'Standup',        'Run/facilitate a live standup'),
  ('PROJECT_CREATE',           'Admin',          'Create a new project'),
  ('PROJECT_UPDATE_DESC',      'Admin',          'Update project description'),
  ('MAINTENANCE_RESYNTHESIZE', 'Maintenance',    'Re-synthesize project description'),
  ('MAINTENANCE_MERGE',        'Maintenance',    'Merge duplicate stakeholder records'),
  ('MAINTENANCE_ARCHIVE',      'Maintenance',    'Archive a project'),
  ('MAINTENANCE_AUDIT',        'Maintenance',    'View audit log'),
  ('PERMISSION_CREATE',        'Admin',          'Add a new permission type to the permissions table')
ON CONFLICT (code) DO NOTHING;

-- ============================================================
-- INDEXES
-- ============================================================
CREATE INDEX IF NOT EXISTS idx_tasks_project    ON ringorag.tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_tasks_deadline   ON ringorag.tasks(deadline) WHERE deadline IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_status     ON ringorag.tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_owner_id   ON ringorag.tasks(owner_id);
CREATE INDEX IF NOT EXISTS idx_tasks_embedding  ON ringorag.tasks USING ivfflat (content_embedding vector_cosine_ops) WITH (lists = 100);

CREATE INDEX IF NOT EXISTS idx_events_project   ON ringorag.events(project_id);
CREATE INDEX IF NOT EXISTS idx_events_date      ON ringorag.events(date);

CREATE INDEX IF NOT EXISTS idx_embeddings_log_source ON ringorag.embeddings_log(source_type, source_id);

-- ============================================================
-- MIGRATION: embeddings_log UNIQUE constraint
-- ============================================================
ALTER TABLE ringorag.embeddings_log
  ADD CONSTRAINT uq_embeddings_log_source UNIQUE (source_type, source_id, content_hash);

-- ============================================================
-- MIGRATION: events.source_file_id
-- ============================================================
ALTER TABLE ringorag.events
  ADD COLUMN IF NOT EXISTS source_file_id INTEGER REFERENCES ringorag.source_files(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_events_source_file ON ringorag.events(source_file_id);

-- ============================================================
-- MIGRATION: tasks.updated_at
-- ============================================================
ALTER TABLE ringorag.tasks ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;

CREATE OR REPLACE FUNCTION ringorag.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN NEW.updated_at = CURRENT_TIMESTAMP; RETURN NEW; END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_tasks_updated_at ON ringorag.tasks;
CREATE TRIGGER trg_tasks_updated_at
  BEFORE UPDATE ON ringorag.tasks
  FOR EACH ROW EXECUTE FUNCTION ringorag.set_updated_at();

-- ============================================================
-- RAG DASHBOARD TABLES (migrated from public schema 2026-03-17)
-- All previously public.rag_* and public.haystack_* tables now
-- live here in ringorag schema.
-- ============================================================

-- Groups (access control)
CREATE TABLE IF NOT EXISTS ringorag.rag_groups (
  id      SERIAL PRIMARY KEY,
  name    TEXT NOT NULL,
  created TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT rag_groups_name_key UNIQUE (name)
);

-- Users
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

-- User <-> Group mapping (legacy)
CREATE TABLE IF NOT EXISTS ringorag.rag_user_groups (
  user_id  INTEGER NOT NULL REFERENCES ringorag.rag_users(id)  ON DELETE CASCADE,
  group_id INTEGER NOT NULL REFERENCES ringorag.rag_groups(id) ON DELETE CASCADE,
  PRIMARY KEY (user_id, group_id)
);

-- User <-> Group mapping (current)
CREATE TABLE IF NOT EXISTS ringorag.rag_user_groups_new (
  id          SERIAL PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES ringorag.rag_users(id)  ON DELETE CASCADE,
  group_id    INTEGER NOT NULL REFERENCES ringorag.rag_groups(id) ON DELETE CASCADE,
  assigned_by INTEGER REFERENCES ringorag.rag_users(id),
  created     TIMESTAMPTZ DEFAULT now(),
  CONSTRAINT rag_user_groups_new_user_id_group_id_key UNIQUE (user_id, group_id)
);

CREATE INDEX IF NOT EXISTS idx_rag_user_groups_new_user  ON ringorag.rag_user_groups_new(user_id);
CREATE INDEX IF NOT EXISTS idx_rag_user_groups_new_group ON ringorag.rag_user_groups_new(group_id);

-- Project <-> Group mapping
CREATE TABLE IF NOT EXISTS ringorag.rag_project_groups (
  project_id INTEGER NOT NULL REFERENCES ringorag.rag_projects(id) ON DELETE CASCADE,
  group_id   INTEGER NOT NULL REFERENCES ringorag.rag_groups(id)   ON DELETE CASCADE,
  PRIMARY KEY (project_id, group_id)
);

CREATE INDEX IF NOT EXISTS idx_rag_project_groups_group ON ringorag.rag_project_groups(group_id);

-- Documents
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

CREATE INDEX IF NOT EXISTS idx_rag_documents_indexed ON ringorag.rag_documents(indexed);

-- Chunks (UUID id, content TEXT, embedding vector(768))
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
CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding
  ON ringorag.rag_chunks USING hnsw (embedding vector_cosine_ops);

-- Haystack vector store
CREATE TABLE IF NOT EXISTS ringorag.haystack_docs (
  id             VARCHAR(128) NOT NULL PRIMARY KEY,
  content        TEXT,
  blob_data      BYTEA,
  blob_meta      JSONB,
  blob_mime_type VARCHAR(255),
  meta           JSONB,
  embedding      vector(768)
);

CREATE INDEX IF NOT EXISTS ringorag_haystack_docs_embedding_idx
  ON ringorag.haystack_docs USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ringorag_haystack_keyword_index
  ON ringorag.haystack_docs USING gin (to_tsvector('english', content));

-- Haystack user <-> project access control
CREATE TABLE IF NOT EXISTS ringorag.haystack_user_projects (
  user_id    INTEGER NOT NULL,
  project_id INTEGER NOT NULL,
  PRIMARY KEY (user_id, project_id)
);

-- Roles (for RBAC on RAG Dashboard)
CREATE TABLE IF NOT EXISTS ringorag.roles (
  id          SERIAL PRIMARY KEY,
  name        VARCHAR(100) NOT NULL UNIQUE,
  description TEXT,
  created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
