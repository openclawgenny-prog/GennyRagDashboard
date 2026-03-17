# Ringorag Configuration

**Single source of truth for all infrastructure and settings.**

## Identity
- **System:** Ringorag
- **Role:** Project oracle, spawnable knowledge management subagent
- **Repository:** `/home/andrei/.openclaw/workspace/ringorag/`

## Known Projects
Projects are **owned by the RAG Dashboard** (`public.rag_projects`). Create/edit/delete projects via the Dashboard UI — Ringorag reads them from there and never manages project CRUD itself.

Ringorag extends `public.rag_projects` with one extra column:
- `description_embedding vector(768)` — auto-maintained by Ringorag after every ingest; used for cosine similarity classification of incoming data

The Haystack `AiPilots` group is shared. All Ringorag documents are pushed there tagged with `meta.rag_tag = project.name`.

**To add a project:** Create it in the RAG Dashboard UI under the AiPilots group. Ringorag will pick it up on next invocation and embed its description automatically.

## Infrastructure (Local, Running)

### Postgres + pgvector
- **Container:** `postgres-pgvector-db-1`
- **Database:** `vectordb`
- **Schema:** `ringorag` (contains: projects, tasks, events, embeddings_log)
- **User:** `andrei`
- **Password:** (none)
- **Password:** `PostgressGreenCat1!`
- **Connection:** `psycopg2.connect(host='127.0.0.1', user='andrei', dbname='vectordb', password='PostgressGreenCat1!')`
- **Schema location:** `schema.sql` (in this repo)
- **Tables:** projects, tasks, events, embeddings_log
- **Vector column:** tasks.content_embedding (768-dim via pgvector)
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
- **Model:** `nomic-embed-text:latest`
- **Embed API:** POST `/api/embeddings`
- **Request payload:** `{"model":"nomic-embed-text:latest","prompt":"<text>"}`
- **Response:** `{"embedding": [0.123, ...], ...}`
- **Dimension:** 768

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

**projects** (in `public.rag_projects`, extended by Ringorag)
- `id` (SERIAL PRIMARY KEY)
- `name` (VARCHAR, UNIQUE) — e.g., "docker-pipeline"
- `description` (TEXT) — auto-synthesized from Haystack docs + extended by user explanations on reclassification
- `description_embedding` (vector(768)) — for similarity-based classification
- `rag_group` (VARCHAR, DEFAULT 'AiPilots') — Haystack document group
- `rag_tag` (VARCHAR) — project name as Haystack metadata tag
- `tags` (TEXT[]) — e.g., {ai, infrastructure}
- `doc_count` (INT, DEFAULT 0) — number of ingested documents
- `created_at` (TIMESTAMP)
- `updated_at` (TIMESTAMP)

**stakeholders** (in `ringorag.stakeholders`)
- `id` (SERIAL PRIMARY KEY)
- `name` (VARCHAR) — person or organization name
- `role` (VARCHAR) — e.g. "Product Owner", "Client", "Developer"
- `email` (VARCHAR)
- `telegram` (VARCHAR)
- `phone` (VARCHAR)
- `organization` (VARCHAR)
- `notes` (TEXT) — freeform extra context
- `name_embedding` (vector(768)) — embedding of name+role+notes for fuzzy person matching in incoming text
- `created_at`, `updated_at` (TIMESTAMP)

**stakeholder_projects** (in `ringorag.stakeholder_projects`)
- `stakeholder_id` (FK → stakeholders.id)
- `project_id` (FK → rag_projects.id)
- `relationship` (VARCHAR) — e.g. "owner", "client", "contributor"

**pending_classification** (in `ringorag.pending_classification`)
- `id` (SERIAL PRIMARY KEY)
- `raw_text` (TEXT) — original input that could not be classified
- `source_channel` (VARCHAR)
- `haystack_doc_id` (VARCHAR) — already indexed in Haystack under ToBeClassified project
- `top_candidates` (JSONB) — [{project_id, name, similarity_score}, ...]
- `agent_question` (TEXT) — question Ringorag asked the user
- `user_explanation` (TEXT) — user's reply explaining why a certain project is correct
- `resolved_project_id` (FK → rag_projects.id) — set when resolved
- `status` (VARCHAR: pending/resolved/dismissed)
- `created_at` (TIMESTAMP)
- `resolved_at` (TIMESTAMP)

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
- `haystack_doc_id` (VARCHAR, nullable) — ID of the Haystack document this task was extracted from
- `content_embedding` (vector(768), nullable)
- `created_at` (TIMESTAMP)

**events**
- `id` (SERIAL PRIMARY KEY)
- `project_id` (FK → projects.id)
- `title` (VARCHAR)
- `description` (TEXT)
- `date` (DATE)
- `source` (VARCHAR, e.g., calendar, milestone)
- `haystack_doc_id` (VARCHAR, nullable) — ID of the Haystack document this event was extracted from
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
