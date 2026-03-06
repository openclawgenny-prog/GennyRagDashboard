-- Ringorag Postgres Schema
-- Database: vectordb
-- Schema: ringorag
-- User: andrei
-- Extensions: pgvector (for vector similarity search)

-- Enable pgvector extension (if not already enabled)
CREATE EXTENSION IF NOT EXISTS vector;

-- Create schema if it doesn't exist
CREATE SCHEMA IF NOT EXISTS ringorag;

-- projects table: central registry of all tracked projects
CREATE TABLE IF NOT EXISTS ringorag.projects (
  id SERIAL PRIMARY KEY,
  name VARCHAR(255) UNIQUE NOT NULL,
  description TEXT,  -- auto-synthesized from ingested documents
  description_embedding vector(384),  -- for similarity-based project classification
  tags TEXT[],  -- e.g., {ai, infrastructure, priority}
  rag_group VARCHAR(100) DEFAULT 'AiPilots',  -- Haystack document group
  rag_tag VARCHAR(255),  -- project name as Haystack metadata tag (auto-set)
  doc_count INT DEFAULT 0,  -- number of documents ingested for this project
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- tasks table: individual tasks/TODOs for each project
CREATE TABLE IF NOT EXISTS ringorag.tasks (
  id SERIAL PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES ringorag.projects(id) ON DELETE CASCADE,
  title VARCHAR(255) NOT NULL,
  owner VARCHAR(255),  -- person or role responsible
  deadline TIMESTAMP,  -- nullable; some tasks are ongoing
  priority VARCHAR(50) DEFAULT 'medium',  -- high, medium, low
  status VARCHAR(50) DEFAULT 'todo',  -- todo, in-progress, done, blocked
  source_channel VARCHAR(100),  -- slack, email, calendar, manual, etc.
  raw_text TEXT,  -- original source text for traceability
  content_embedding vector(384),  -- Ollama all-minilm:latest embedding (384-dim)
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- events table: project milestones, meetings, launches, etc.
CREATE TABLE IF NOT EXISTS ringorag.events (
  id SERIAL PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES ringorag.projects(id) ON DELETE CASCADE,
  title VARCHAR(255) NOT NULL,
  description TEXT,
  date DATE NOT NULL,
  source VARCHAR(100),  -- calendar, milestone, announcement, etc.
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- embeddings_log table: audit trail and dedup tracking for embeddings
CREATE TABLE IF NOT EXISTS ringorag.embeddings_log (
  id SERIAL PRIMARY KEY,
  source_type VARCHAR(50) NOT NULL,  -- task, event, note
  source_id INTEGER NOT NULL,  -- references tasks.id, events.id, etc.
  content_hash VARCHAR(64),  -- SHA256 of original content for dedup
  embedded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_tasks_deadline ON tasks(deadline) WHERE deadline IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_owner ON tasks(owner);
CREATE INDEX IF NOT EXISTS idx_events_project ON events(project_id);
CREATE INDEX IF NOT EXISTS idx_events_date ON events(date);
CREATE INDEX IF NOT EXISTS idx_embeddings_log_source ON embeddings_log(source_type, source_id);
CREATE INDEX IF NOT EXISTS idx_projects_rag_tag ON projects(rag_tag);
CREATE INDEX IF NOT EXISTS idx_projects_rag_group ON projects(rag_group);

-- Vector index for similarity search on task embeddings
CREATE INDEX IF NOT EXISTS idx_tasks_embedding ON tasks USING ivfflat (content_embedding vector_cosine_ops) WITH (lists = 100);

-- Vector index for project description similarity (for auto-classification)
CREATE INDEX IF NOT EXISTS idx_projects_description_embedding ON projects USING ivfflat (description_embedding vector_cosine_ops) WITH (lists = 10);

-- Seed initial projects (optional; can be overridden)
INSERT INTO projects (name, description, rag_group, rag_tag, tags) VALUES
  ('docker-pipeline', 'Docker containerization and CI/CD workflows. Focus on container orchestration, pipeline automation, and deployment strategies.', 'AiPilots', 'docker-pipeline', '{docker,ci-cd,infrastructure}'),
  ('trading-playground', 'Trading bot development and experimentation. Includes bot strategies, backtesting, live trading experiments, and market analysis.', 'AiPilots', 'trading-playground', '{trading,bots,ml}'),
  ('openclaw-subagents', 'OpenClaw agent orchestration and skills. Covers subagent spawning, skill management, and distributed agent workflows.', 'AiPilots', 'openclaw-subagents', '{openclaw,agents,orchestration}')
ON CONFLICT (name) DO NOTHING;
