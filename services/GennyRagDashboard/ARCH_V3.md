GennyRagDashboard — ARCH_V3

1. DB Schema Changes Needed

Goals
- Enforce document visibility by group membership
- Track indexing status and Haystack IDs for documents/chunks
- Allow admin-managed user-group assignments with audit info

New tables / columns

A. rag_documents (add columns)
- visibility_groups: (remove — use project->group mapping). Instead add:
- indexed BOOLEAN DEFAULT FALSE NOT NULL -- whether we attempted indexing
- haystack_index_id TEXT NULL      -- haystack index identifier (if applicable)
- haystack_doc_count INT DEFAULT 0 -- number of chunks indexed
- uploaded_by INT NULL REFERENCES rag_users(id)
- checksum TEXT NULL               -- optional content checksum for reindex detection

Migration SQL (safe, additive)

ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS indexed BOOLEAN DEFAULT FALSE NOT NULL;

ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS haystack_index_id TEXT;

ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS haystack_doc_count INT DEFAULT 0;

ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS uploaded_by INT REFERENCES rag_users(id);

ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS checksum TEXT;

B. rag_users (add columns)
- last_seen TIMESTAMPTZ NULL -- optional admin/usage
- display_name TEXT NULL

ALTER TABLE rag_users
  ADD COLUMN IF NOT EXISTS last_seen TIMESTAMP WITH TIME ZONE;

ALTER TABLE rag_users
  ADD COLUMN IF NOT EXISTS display_name TEXT;

C. rag_user_groups (add PK + created)
- ensure there is an id or unique constraint to simplify updates

CREATE TABLE IF NOT EXISTS rag_user_groups_new (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES rag_users(id) ON DELETE CASCADE,
  group_id INT NOT NULL REFERENCES rag_groups(id) ON DELETE CASCADE,
  assigned_by INT NULL REFERENCES rag_users(id),
  created TIMESTAMPTZ DEFAULT now(),
  UNIQUE(user_id, group_id)
);

-- migrate existing rows (if rag_user_groups currently a two-column table)
INSERT INTO rag_user_groups_new (user_id, group_id)
SELECT user_id, group_id FROM rag_user_groups
ON CONFLICT DO NOTHING;

-- keep original rag_user_groups for compatibility or rename after validation

D. rag_projects: keep existing group_id but also keep many-to-many rag_project_groups. No change needed.

E. chunks table (optional but recommended)
- Create a rag_chunks table to track document chunks and haystack ids

CREATE TABLE IF NOT EXISTS rag_chunks (
  id SERIAL PRIMARY KEY,
  document_id INT NOT NULL REFERENCES rag_documents(doc_id) ON DELETE CASCADE,
  chunk_index INT NOT NULL,
  text TEXT,
  metadata JSONB DEFAULT '{}'::jsonb,
  haystack_id TEXT,
  created TIMESTAMPTZ DEFAULT now(),
  UNIQUE(document_id, chunk_index)
);

Rationale: Tracking chunks allows reconciliation, reindexing selective chunks, and responding to search hits with original chunk source and offsets.


2. API Changes Needed

Principles
- All endpoints must enforce auth and check user's group membership (unless is_admin)
- Keep current endpoints but extend behavior; add a few specialized endpoints

A. Auth middleware
- Add JWT-based auth (if not present) or session cookies. Each request must set request.user (id,is_admin,groups[])
- Endpoint: GET /api/me already exists — include groups list and is_admin

Response shape: {id, username, display_name, is_admin, groups: [{id,name}], created}

B. New/Changed endpoints

1) Tree endpoint (single call)
GET /api/tree
- Purpose: returns Groups → Projects → Documents (documents inline, minimal metadata)
- Behavior: if user.is_admin => return all groups; otherwise return only groups where user is member (via rag_user_groups_new)
- Response shape:
[
  { id, name, projects: [ { id, name, groups: [..], documents: [ {doc_id, filename, indexed, indexed_at, chunk_count, mime_type, project_id} ] } ] }
]
- Implementation notes: single DB query with joins and JSON aggregation (avoid N+1)
SQL example (Postgres):
SELECT g.id, g.name,
  jsonb_agg(DISTINCT jsonb_build_object('id', p.id, 'name', p.name, 'documents', COALESCE(pd.docs, '[]'::jsonb))) FILTER (WHERE p.id IS NOT NULL) AS projects
FROM rag_groups g
LEFT JOIN rag_project_groups pg ON pg.group_id = g.id
LEFT JOIN rag_projects p ON p.id = pg.project_id OR p.group_id = g.id
LEFT JOIN (
  SELECT d.project_id, jsonb_agg(jsonb_build_object('doc_id', d.doc_id,'filename',d.filename,'indexed',d.indexed,'indexed_at',d.indexed_at,'chunk_count',d.chunk_count,'mime_type',d.mime_type)) AS docs
  FROM rag_documents d
  GROUP BY d.project_id
) pd ON pd.project_id = p.id
WHERE (g.id = ANY($1::int[])) -- $1 is allowed group ids for user
GROUP BY g.id, g.name;

2) User-group management (admin)
POST /api/admin/users/{id}/groups
Body: { add: [group_id...], remove: [group_id...] }
- Admin only. Server updates rag_user_groups_new accordingly and records assigned_by.
- Responses: new list of groups for the user

3) GET/PUT /api/projects/{id}/groups remains useful — ensure writes validate group membership

4) Document upload changes
POST /api/upload
- Accept multipart file, project_id
- Server: save file to storage (existing stored_path behavior), compute checksum, create rag_documents row with uploaded_by=current_user, indexed=false, chunk_count=0
- Kick off indexing job (sync or background): /api/documents/{doc_id}/index (POST) or start background worker/task queue
- Return document metadata and indexing job id

5) Index endpoint
POST /api/documents/{doc_id}/index
Body: { force: boolean }
- Server will: read file, chunk it, create rag_chunks entries, call Haystack import/index API, update rag_documents.indexed=true, haystack_index_id if returned, haystack_doc_count
- Support sync (wait) or async (queue) via ?async=true

6) Search changes
POST /api/search
- Accept { query, project_ids?, group_ids?, top_k?, filter?:{mime_type,...} }
- Server: determine allowed group_ids for user (unless admin), restrict results to those groups/projects
- Query Haystack RAG endpoint (vector search + pipeline) with metadata filter: {project_id IN allowed_projects OR group_id IN allowed_groups}
- Return: results with source metadata: {score, document_id, chunk_index, text, filename, project_id, group_id, haystack_id}

7) GET /api/documents?project_id= existing — enforce visibility filter (only allowed projects or admin)

8) Admin users endpoints extended
- When creating users (POST /api/admin/users) accept groups[] to assign initially
- PUT /api/admin/users/{id} allow setting groups[] replacing membership

C. Visibility enforcement
- Every DB query that returns documents must join through project->project_groups->group and check against user's groups OR user.is_admin
- Implement a small helper: allowed_group_ids = user.is_admin ? ALL : SELECT group_id FROM rag_user_groups_new WHERE user_id = user.id
- Cache allowed_group_ids in session for the request


3. Data Flow

A. Upload → chunk → index flow (detailed)
1) Client uploads file via POST /api/upload (multipart + project_id)
2) Server stores file to storage (e.g., /data/docs/<uuid>), computes checksum, inserts rag_documents (indexed=false, uploaded_by=id)
3) Server triggers indexing:
   - Option A: synchronous: call /api/documents/{doc_id}/index
   - Option B: background worker via Redis/RQ/Celery: push job {doc_id, project_id, stored_path, checksum, uploaded_by}
4) Index job steps:
   a) Read file and extract text per MIME type (PDF, docx, txt, etc.) using existing extractor (or Apache Tika)
   b) Chunk text into overlapping segments (configurable chunk_size=1000 tokens, overlap=200 tokens) — store chunk ordering
   c) For each chunk: insert into rag_chunks (document_id, chunk_index, text, metadata JSONB {document_id, filename, project_id, group_id})
   d) Prepare batch payload for Haystack API: documents = [{content: chunk_text, meta: {document_id, chunk_index, filename, project_id, group_id, source_path}}...]
   e) Call Haystack pipeline: POST http://127.0.0.1:8000/index (or the Haystack-specific endpoint) with model/embedding instructions (depends on deployed Haystack API)
   f) On success, store returned haystack IDs (if present) in rag_chunks.haystack_id and set rag_documents.indexed=true, haystack_index_id=returned_index_id, haystack_doc_count = number of chunks
   g) Log failures and mark rag_documents.indexed=false with error metadata when necessary

Notes on Haystack APIs (v2)
- Use the REST endpoint your Haystack deployment exposes. Typical flow: send documents to the document store + embedding model; then run indexing/pipeline. Confirm exact endpoints (e.g., /document_store/documents or /api/index).
- Include metadata in each chunk payload so search results can report source document, project, and group.

B. Search flow
1) Client POST /api/search with query, optional filters
2) Server validates user permissions and computes allowed groups/projects
3) Server constructs Haystack query with metadata filter to restrict to allowed projects/groups and forwards request to Haystack RAG endpoint (e.g., /pipeline/run with retriever+reader)
4) Haystack returns hits with score and meta (document_id, chunk_index, filename, project_id)
5) Server enriches hits with DB lookups if needed (e.g., filename, project/group names) and returns results to client

Return shape per hit:
{score, text, document: {doc_id, filename, project_id, project_name, group_id, group_name}, chunk_index, haystack_id}

C. Auth/visibility flow
- On login, server generates JWT (or session) containing user_id and is_admin flag; server also computes user's group list and returns on /api/me
- For each request: middleware decodes token, loads user record and group ids (cache for request), adds to request context
- Authorization rules:
  - Admin: can see all groups/projects/documents and manage users/groups
  - Non-admin: can only see groups returned by rag_user_groups_new mapping
  - Project-level: if a project belongs to multiple groups (rag_project_groups), any group membership that includes that project makes its documents visible
- Implementation: Compute allowed_group_ids, then allowed_project_ids = SELECT DISTINCT project_id FROM rag_project_groups WHERE group_id IN allowed_group_ids UNION projects where projects.group_id IN allowed_group_ids
- All document queries filter by document.project_id IN allowed_project_ids


4. Backend Architecture Notes

A. build_dashboard_html()
- Current: single HTML string returned by FastAPI route. Contains inline JS (vanilla), CSS (dark), and many DOM event handlers. File is ~750 lines and serves as the SPA shell.
- Limitations: hard to maintain, large in-memory string, no build pipeline, mixing backend and frontend logic.

Recommendations for v3
- Keep single-page behavior but split concerns and serve static assets:
  - Move HTML shell to templates/index.html (Jinja2) or keep minimal string but load JS/CSS from /static/
  - Extract JS into /static/js/app.js and CSS into /static/css/style.css (light theme). Prefer a tiny build step (esbuild) if tooling allowed.
- Replace monolithic inline JS with a small frontend framework or structured vanilla code. Options:
  - Lightweight: use StimulusJS or Alpine.js for small reactive bits
  - Moderate: use React with Vite if willing to add build dependency
- State management:
  - Use a single source of truth JS store (simple object + events or small library like Zustand for React)
  - Cache /api/tree result and only re-fetch diffs for changes (e.g., after upload or group changes)
- Background jobs & async indexing:
  - Add a small worker using RQ (Redis Queue) or Celery to perform indexing. This prevents blocking HTTP requests and allows retries.
  - Provide endpoint for job status: GET /api/jobs/{job_id}

B. Server structure improvements
- app.py currently builds HTML string. Restructure:
  - /app.py: FastAPI app and routes
  - /services/ (haystack_integration.py, indexing_worker.py)
  - /models/ (pydantic schemas)
  - /db/ (queries.py, migrations)
  - /static/ (js, css)
- Add dependency injection: get_db(), get_current_user() used in endpoints
- Add logging and structured error handling. Use /tmp/rag-dash.log already present; ensure indexing worker logs there as well.

C. Security
- Store password hashes (bcrypt) if not already
- Protect admin endpoints with additional checks
- Rate-limit search endpoint to prevent abuse

D. UI/UX specifics
- Light color scheme: define CSS variables (--bg, --panel, --text)
- Compact layout: left pane tree, central search/results, right pane details
- All buttons call APIs: tree expand loads documents on-demand or from cached /api/tree


5. Migration Plan

Overview
- Run additive migrations to add columns/tables. Do not drop any existing tables/data.
- Backfill data for new columns where feasible.

Immediate SQL to run before deploy

-- 1. Add columns to rag_documents and rag_users
ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS indexed BOOLEAN DEFAULT FALSE NOT NULL;
ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS haystack_index_id TEXT;
ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS haystack_doc_count INT DEFAULT 0;
ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS uploaded_by INT REFERENCES rag_users(id);
ALTER TABLE rag_documents
  ADD COLUMN IF NOT EXISTS checksum TEXT;

ALTER TABLE rag_users
  ADD COLUMN IF NOT EXISTS last_seen TIMESTAMP WITH TIME ZONE;
ALTER TABLE rag_users
  ADD COLUMN IF NOT EXISTS display_name TEXT;

-- 2. Create rag_user_groups_new and migrate
CREATE TABLE IF NOT EXISTS rag_user_groups_new (
  id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES rag_users(id) ON DELETE CASCADE,
  group_id INT NOT NULL REFERENCES rag_groups(id) ON DELETE CASCADE,
  assigned_by INT NULL REFERENCES rag_users(id),
  created TIMESTAMPTZ DEFAULT now(),
  UNIQUE(user_id, group_id)
);

INSERT INTO rag_user_groups_new (user_id, group_id)
SELECT user_id, group_id FROM rag_user_groups
ON CONFLICT DO NOTHING;

-- 3. Create rag_chunks
CREATE TABLE IF NOT EXISTS rag_chunks (
  id SERIAL PRIMARY KEY,
  document_id INT NOT NULL REFERENCES rag_documents(doc_id) ON DELETE CASCADE,
  chunk_index INT NOT NULL,
  text TEXT,
  metadata JSONB DEFAULT '{}'::jsonb,
  haystack_id TEXT,
  created TIMESTAMPTZ DEFAULT now(),
  UNIQUE(document_id, chunk_index)
);

Backfill steps
- For existing rag_documents that appear to be indexed already (indexed_at not null):
  UPDATE rag_documents SET indexed = TRUE, haystack_doc_count = COALESCE(chunk_count, 0) WHERE indexed_at IS NOT NULL;

- Optionally compute checksum for existing files by reading stored_path and hashing — run offline script to populate rag_documents.checksum

- Migrate rag_user_groups_new to replace rag_user_groups once tested: rename tables

Operational rollout
1) Run DB migrations (SQL above) during maintenance window
2) Deploy backend code that supports new endpoints but keeps compatibility with old endpoints
3) Start background worker service and test indexing with a sample small document
4) Run backfill scripts to populate rag_chunks only for documents that need reindexing. Prefer to reindex on-demand rather than mass reindexing all docs.

Notes on reindex strategy
- If Haystack index already exists for prior docs and can be connected, prefer to read haystack metadata to backfill rag_chunks.haystack_id and haystack_doc_count where possible
- Otherwise, mark all existing docs with indexed = FALSE and schedule reindex jobs gradually (throttled)


Appendix: Example Indexing pseudo-code (server-side)

def index_document(doc_id):
    doc = db.fetch_document(doc_id)
    text = extract_text(doc.stored_path, doc.mime_type)
    chunks = chunk_text(text, chunk_size=1000, overlap=200)
    for i, chunk in enumerate(chunks):
        id = db.insert_chunk(document_id=doc_id, chunk_index=i, text=chunk, metadata={...})
    payload = [ {"content": c.text, "meta": c.metadata } for c in db.get_chunks(doc_id) ]
    res = haystack.post('/index', json={"documents": payload})
    if res.ok:
        db.update_document(doc_id, indexed=True, haystack_doc_count=len(chunks), haystack_index_id=res.index_id)
        db.update_chunks_haystack_ids(doc_id, res.ids)


Deliverable location
- /home/andrei/.openclaw/workspace/services/GennyRagDashboard/ARCH_V3.md


End of ARCH_V3.md
