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

-- Vector index for cosine similarity classification
CREATE INDEX IF NOT EXISTS idx_rag_projects_embedding
  ON public.rag_projects USING ivfflat (description_embedding vector_cosine_ops) WITH (lists = 10);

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
-- EMBEDDINGS LOG (dedup + audit)
-- ============================================================
CREATE TABLE IF NOT EXISTS ringorag.embeddings_log (
  id SERIAL PRIMARY KEY,
  source_type VARCHAR(50) NOT NULL,  -- task, event, note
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
