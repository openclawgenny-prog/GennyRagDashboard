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
-- Projects are defined in public.rag_projects (managed via RAG Dashboard UI).
-- Ringorag reads projects from there — never creates or deletes them.
-- We extend it with description_embedding for classification.

-- Extend public.rag_projects with embedding column (idempotent)
ALTER TABLE public.rag_projects ADD COLUMN IF NOT EXISTS description_embedding vector(384);

-- doc_count is intentionally NOT stored — derive it at query time:
-- SELECT p.id, p.name,
--   (SELECT COUNT(*) FROM ringorag.source_files sf WHERE sf.project_id = p.id) AS file_count,
--   (SELECT COUNT(*) FROM ringorag.tasks t WHERE t.project_id = p.id) AS task_count,
--   (SELECT COUNT(*) FROM ringorag.events e WHERE e.project_id = p.id) AS event_count
-- FROM public.rag_projects p;

-- Vector index for cosine similarity classification
CREATE INDEX IF NOT EXISTS idx_rag_projects_embedding
  ON public.rag_projects USING ivfflat (description_embedding vector_cosine_ops) WITH (lists = 10);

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
  project_id     INTEGER NOT NULL REFERENCES public.rag_projects(id) ON DELETE CASCADE,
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
  resolved_project_id INTEGER REFERENCES public.rag_projects(id),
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
  project_id INTEGER NOT NULL REFERENCES public.rag_projects(id) ON DELETE CASCADE,
  title VARCHAR(255) NOT NULL,
  owner VARCHAR(255),
  deadline TIMESTAMP,
  priority VARCHAR(50) DEFAULT 'medium',   -- high, medium, low
  status VARCHAR(50) DEFAULT 'todo',        -- todo, in-progress, done, blocked
  source_channel VARCHAR(100),              -- slack, email, calendar, manual, etc.
  raw_text TEXT,
  haystack_doc_id VARCHAR(255),             -- ID of the Haystack document this task was extracted from
  content_embedding vector(384),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- EVENTS (Ringorag-owned)
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.events (
  id SERIAL PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES public.rag_projects(id) ON DELETE CASCADE,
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
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.source_files (
  id SERIAL PRIMARY KEY,
  uuid VARCHAR(36) NOT NULL UNIQUE,         -- UUID prefix used in filename
  original_filename VARCHAR(512),           -- original name before UUID prefix
  file_path VARCHAR(1024) NOT NULL,         -- full path: /mnt/data_disk/data/rag-docs/originals/<uuid>_<name>
  meta_path VARCHAR(1024),                  -- full path: /mnt/data_disk/data/rag-docs/meta/<uuid>.json
  mime_type VARCHAR(100),                   -- e.g. application/pdf, text/plain
  file_size_bytes BIGINT,
  content_hash VARCHAR(64),                 -- SHA256 of file content for dedup
  project_id INTEGER REFERENCES public.rag_projects(id) ON DELETE SET NULL,
  source_channel VARCHAR(100),              -- where file came from: upload, email, slack, etc.
  haystack_doc_id VARCHAR(255),             -- Haystack document ID of the indexed content
  ingest_status VARCHAR(50) DEFAULT 'pending',  -- pending, indexed, failed
  ingest_error TEXT,                        -- error message if ingest_status = failed
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  indexed_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_source_files_uuid        ON ringorag.source_files(uuid);
CREATE INDEX IF NOT EXISTS idx_source_files_project     ON ringorag.source_files(project_id);
CREATE INDEX IF NOT EXISTS idx_source_files_hash        ON ringorag.source_files(content_hash);
CREATE INDEX IF NOT EXISTS idx_source_files_status      ON ringorag.source_files(ingest_status);

-- Add source_file_id FK to tasks (nullable — not all tasks come from files)
ALTER TABLE ringorag.tasks ADD COLUMN IF NOT EXISTS source_file_id INTEGER REFERENCES ringorag.source_files(id) ON DELETE SET NULL;

-- Add source_file_id FK to events
ALTER TABLE ringorag.events ADD COLUMN IF NOT EXISTS source_file_id INTEGER REFERENCES ringorag.source_files(id) ON DELETE SET NULL;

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
-- INDEXES
-- ============================================================
CREATE INDEX IF NOT EXISTS idx_tasks_project    ON ringorag.tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_tasks_deadline   ON ringorag.tasks(deadline) WHERE deadline IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_status     ON ringorag.tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_owner      ON ringorag.tasks(owner);
CREATE INDEX IF NOT EXISTS idx_tasks_embedding  ON ringorag.tasks USING ivfflat (content_embedding vector_cosine_ops) WITH (lists = 100);

CREATE INDEX IF NOT EXISTS idx_events_project   ON ringorag.events(project_id);
CREATE INDEX IF NOT EXISTS idx_events_date      ON ringorag.events(date);

CREATE INDEX IF NOT EXISTS idx_embeddings_log_source ON ringorag.embeddings_log(source_type, source_id);
