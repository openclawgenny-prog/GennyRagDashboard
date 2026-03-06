# Ringorag Configuration

**Single source of truth for all infrastructure and settings.**

## Identity
- **System:** Ringorag
- **Role:** Project oracle, spawnable knowledge management subagent
- **Repository:** `/home/andrei/.openclaw/workspace/ringorag/`

## Known Projects
Projects are **owned by Postgres** (`ringorag.projects`). Haystack is a downstream RAG index — documents are pushed there after Postgres writes, tagged with the project name.

Each project has:
- `name` — unique identifier, used as Haystack metadata tag (`rag_tag`)
- `description` — human-readable summary, used for semantic classification of incoming data
- `description_embedding` — 384-dim vector (Ollama all-minilm:latest), used for cosine similarity classification via pgvector
- `rag_group` — always `AiPilots` (team-wide Haystack group)

Current projects (seed data in `schema.sql`):
- `docker-pipeline` — Docker containerization and CI/CD workflows
- `trading-playground` — Trading bot development and experimentation
- `openclaw-subagents` — OpenClaw agent orchestration and skills

To add/edit projects: `INSERT`/`UPDATE` in `ringorag.projects`. Haystack receives documents tagged with the project name — it does **not** store project config.

## Infrastructure (Local, Running)

### Postgres + pgvector
- **Container:** `postgres-pgvector-db-1`
- **Database:** `vectordb`
- **Schema:** `ringorag` (contains: projects, tasks, events, embeddings_log)
- **User:** `andrei`
- **Password:** (none)
- **Password:** `PostgressGreenCat1!`
- **Connection:** `psycopg2.connect(host='172.21.0.2', user='andrei', dbname='vectordb', password='PostgressGreenCat1!')`
- **Schema location:** `schema.sql` (in this repo)
- **Tables:** projects, tasks, events, embeddings_log
- **Vector column:** tasks.content_embedding (384-dim via pgvector)
- **Project descriptions:** Auto-synthesized from ingested Haystack documents

### Haystack RAG
- **Endpoint:** `http://127.0.0.1:8000`
- **Health check:** `curl http://127.0.0.1:8000/health`
- **Document group:** `AiPilots` (team-wide RAG storage)
- **Document collections:** One per project (tagged by project name in metadata)
- **RAG query endpoint:** POST `/query`
- **Ingest endpoint:** POST `/documents` (or direct indexing)

### Ollama Embeddings
- **Endpoint:** `http://172.17.0.2:11434`
- **Model:** `all-minilm:latest`
- **Embed API:** POST `/api/embeddings`
- **Request payload:** `{"model":"all-minilm:latest","prompt":"<text>"}`
- **Response:** `{"embedding": [0.123, ...], ...}`
- **Dimension:** 384

### Portainer (for monitoring)
- **URL:** `http://127.0.0.1:9000`
- **API Key:** `ptr_KIihZqMjydnFofN4j/ypFBa8di1xT9JnXiL4gkQy0R4=`
- **Endpoint ID:** 3

## Operation Modes

### 1. INGEST
**Purpose:** Classify and store new project knowledge.

**Input:** Raw text (meeting notes, Slack messages, emails, etc.)

**Steps:**
1. Embed input text via Ollama
2. Compare embedding against all projects' description embeddings (cosine similarity via pgvector)
3. Assign to best-matching project (similarity > 0.6, else create new project candidate)
4. Extract tasks and deadlines from text
5. Store in Postgres (tasks, embeddings_log)
6. POST to Haystack under AiPilots group with project tag
7. Retrieve all project docs from Haystack
8. Synthesize updated project description
9. Update projects.description and description_embedding in Postgres

**Command:** `./ingest.sh "<raw_text>" [project_name]`

### 2. QUERY
**Purpose:** Answer project-specific questions via RAG + SQL.

**Input:** Natural language question + optional project filter

**Steps:**
1. Query Haystack RAG with project filter (AiPilots group, project tag)
2. Supplement with Postgres SQL for structured data (tasks, events)
3. Return synthesized answer with sources

**Command:** `./query.sh "<question>" [project_name]`

### 3. LOOKAHEAD
**Purpose:** Surface upcoming deadlines and prep tasks.

**Input:** Optional project filter

**Steps:**
1. Query tasks with deadline in next 7 days
2. Return tasks ordered by deadline
3. Include owner, priority, status, related events

**Command:** `./query.sh "lookahead" [project_name]`

## Schema Reference (in `ringorag` schema)

**projects**
- `id` (SERIAL PRIMARY KEY)
- `name` (VARCHAR, UNIQUE) — e.g., "docker-pipeline"
- `description` (TEXT) — auto-synthesized from Haystack docs
- `description_embedding` (vector(384)) — for similarity-based classification
- `rag_group` (VARCHAR, DEFAULT 'AiPilots') — Haystack document group
- `rag_tag` (VARCHAR) — project name as Haystack metadata tag
- `tags` (TEXT[]) — e.g., {ai, infrastructure}
- `doc_count` (INT, DEFAULT 0) — number of ingested documents
- `created_at` (TIMESTAMP)
- `updated_at` (TIMESTAMP)

**tasks**
- `id` (SERIAL PRIMARY KEY)
- `project_id` (FK → projects.id)
- `title` (VARCHAR)
- `owner` (VARCHAR)
- `deadline` (TIMESTAMP, nullable)
- `priority` (VARCHAR: high/medium/low)
- `status` (VARCHAR: todo/in-progress/done/blocked)
- `source_channel` (VARCHAR, e.g., slack, email, manual)
- `raw_text` (TEXT)
- `content_embedding` (vector(384), nullable)
- `created_at` (TIMESTAMP)

**events**
- `id` (SERIAL PRIMARY KEY)
- `project_id` (FK → projects.id)
- `title` (VARCHAR)
- `description` (TEXT)
- `date` (DATE)
- `source` (VARCHAR, e.g., calendar, milestone)
- `created_at` (TIMESTAMP)

**embeddings_log**
- `id` (SERIAL PRIMARY KEY)
- `source_type` (VARCHAR: task, event, note)
- `source_id` (INTEGER)
- `content_hash` (VARCHAR, for dedup)
- `embedded_at` (TIMESTAMP)

## Polling & Sync
- **Ingest batch size:** 50 items max per sync
- **Haystack sync interval:** Every 30 minutes (configurable per spawn)
- **Task deadline check:** Query daily for 7-day lookahead
- **Project description update:** On every ingest, after Haystack indexing

## Notes
- All times are UTC unless otherwise specified
- Embeddings are recalculated only if content hash differs
- Haystack indexing is asynchronous; check health before queries
- Never hallucinate project assignments; when unsure, ask the caller
- Project classification uses cosine similarity; threshold is 0.6
- The RAG group "AiPilots" is shared team infrastructure; Ringorag is one of many agents that may ingest into it
