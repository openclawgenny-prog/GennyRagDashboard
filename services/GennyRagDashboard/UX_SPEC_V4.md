# GennyRagDashboard — UX_SPEC_V4

## Overview (v4 Enhancements)

Building on UX_SPEC_V3's solid two-column layout and component foundation, V4 adds critical user-facing features:

1. **Document Detail Pane** — Click a document row to expand a collapsible detail panel below with full metadata, indexed status, and scrollable text preview
2. **RAG Search Window** — Dedicated search interface with filters (group, project, top_k slider) and scored results with highlighting
3. **Drag-and-Drop** — Documents draggable between projects; visual feedback and toast confirmation
4. **Real Stats** — Dashboard displays actual DB counts (documents, chunks, groups, projects, disk usage)
5. **Document List Improvements** — File size in KB, "Indexing…" status chip, admin-only delete bin icon, inline delete confirmation
6. **Admin-Only Enforcement** — Delete and move operations restricted by role; non-admin UI grayed out with disabled cursor

---

## 1. Layout Diagram (ASCII) — V4 Enhanced

```
+---────────────────────────────────────────────────────────────────────────+
| TOPBAR (sticky)                                                            |
| [Logo] [Search bar] [Stats badge] [User Badge][Gear][Logout]            |
+----------+----------------------------+----------------------------------+
| LEFT     | RIGHT PANE                                                     |
| SIDEBAR  | ────────────────────────────────────────────────────────────|
| (280px)  | Context header (breadcrumbs, Upload action)                |
|          | ────────────────────────────────────────────────────────────|
| Groups   | Main area (project view / search results / welcome)       |
| Projects | - Document list (table rows with drag handles)            |
| Docs     |   - Row: [drag-icon] [filename] [size] [chunks] [date]    |
| (tree)   |   - Bin icon (admin=red, non-admin=greyed)                |
|          |                                                             |
|          | DETAIL PANE (when doc selected, collapsed by default)     |
|          | ────────────────────────────────────────────────────────────|
|          | Filename | Size | Type | Indexed | Chunks | Uploaded by |Date|
|          | Scrollable raw text content (max height 300px)             |
|          |                                                             |
|          | SEARCH RESULTS (when in search mode)                      |
|          | ────────────────────────────────────────────────────────────|
|          | Query: [input] Filters: [Group ▼] [Project ▼] Top-K [5▼]  |
|          | Results:                                                   |
|          |  [Score bar] Filename | Snippet | Project/Group | [open] |
|          |  [Score bar] ...                                           |
+----------+---────────────────────────────────────────────────────────────+
| FOOTER (toast container, fixed bottom-right)                              |
+───────────────────────────────────────────────────────────────────────────+
```

**Key Changes from V3:**
- Left sidebar unchanged (tree structure preserved)
- Right pane now shows:
  - Project view with enhanced document list (size, drag handle, status chips)
  - **Detail pane** (collapsed/expanded) below doc list
  - **Search results view** with filters and score bars
- All panes coexist; document selection expands detail pane inline

---

## 2. Color & Typography (inherited from V3, no changes)

### Semantic tokens
- Primary: `--color-indigo-500: #4f46e5`
- Success: `--success: #10b981`
- Danger: `--danger: #ef4444`
- Warning (for "Indexing…"): `--warning: #f59e0b` (amber-500)

### Type tokens
- Font size base: `--font-size-base: 13.5px`
- Font weight: 400 (regular), 600 (semibold)
- Line height: 1.25

---

## 3. Component Specs (V4 New Components)

### 3.1 Document List — Enhanced for V4

**Structure:**
- Table-like layout with sticky header
- Row height: 40px
- Columns: [drag-handle] [filename] [size] [chunk-count] [date] [status-chip] [actions]

**Row layout:**
```
|  ⋮⋮  | document.pdf | 512 KB | 48 chunks | Mar 3 | [Indexing…] | […] [🗑] |
|      | ← draggable area (cursor: grab when hover)
```

**Column specs:**
- **Drag handle** (⋮⋮ icon): left padding 8px, width 24px, text-align center, cursor:grab when hovering row
  - On drag start: row opacity 0.5, cursor:grabbing
  - On dragover: target row gets dashed border bottom or light bg highlight
  - On drop: call PATCH /api/documents/{doc_id}/move {project_id: newId}

- **Filename**: bold, left-padded 8px, flex-grow, clickable to expand detail pane
  - Color: --text-default on normal, --color-indigo-500 on hover / active selection

- **Size**: grey text, right-padded 8px
  - Label: "512 KB" (if file_size > 0, else "N/A")
  - Source: rag_documents.file_size or stat() the stored file

- **Chunk count**: grey text, badge-style (rounded 14px, bg-badge)
  - Real count: SELECT COUNT(*) FROM rag_chunks WHERE document_id=X (not cached)

- **Upload date**: muted text (--text-muted), right-padded 8px
  - Format: "Mar 3, 14:22" or relative "2h ago"

- **Status chip**: 
  - If indexed=true: nothing (hidden)
  - If indexed=false AND uploaded < 5 min: show yellow chip "Indexing…" with spinner
    - Poll GET /api/documents/{doc_id} every 3s until indexed=true
    - Auto-remove chip on indexed

- **Actions**: gap 4px, right-padded 8px
  - Ellipsis menu (…): View, Copy filename, Download (if applicable)
  - **Bin icon** 🗑: 
    - **Admin**: red (#ef4444), cursor:pointer, enabled
    - **Non-admin**: grey (#d1d5db), cursor:not-allowed, title="Admin only"
    - On click (admin): show inline delete confirmation (see below)

**Inline Delete Confirmation:**
- Replace bin icon + row with inline confirm state
- Show: "Delete [filename]? [✓ Delete] [✗ Cancel]"
- On Delete: show spinner, call DELETE /api/documents/{id}, on success remove row + toast
- On Cancel: revert to normal row
- On error: show red toast "Failed to delete: [reason]"

**Row hover states:**
- Normal: bg #fff, subtle shadow
- Hover: bg #f8fafc (sidebar color), cursor:pointer on filename area, drag-handle visible
- Selected (detail pane expanded): left border 3px --color-indigo-500, bg-card highlight

---

### 3.2 Document Detail Pane (Collapsible)

**Trigger:** Click document row (not bin icon) → expand detail pane below table (if not already expanded). Click same row again → collapse.

**Layout:**
- Pane position: below document table, full-width (within right pane)
- Header: row with close-icon (×), title "Document Details"
- Body: vertical stack

**Sections:**

**A. Metadata row** (left-aligned, compact)
```
Filename: document.pdf | Size: 512 KB | Type: application/pdf
Indexed: ✓ (green check) | Chunks: 48 | Haystack ID: idx_123abc
Uploaded by: @alice | Date: Mar 3, 2026 14:22 UTC
```
- Use `<details>` or `<dl>` styling with bold labels and grey values

**B. Raw text preview** (scrollable)
- Max height: 300px
- bg: #f8fafc (subtle background)
- padding: 12px
- border: 1px solid --border, border-radius: --r
- Monospace font: "Monaco", "Courier New"
- overflow-y: auto
- Content: text extracted from stored file by mime_type
  - PDF: use pypdf or pdfplumber to extract text
  - DOCX: use python-docx
  - TXT: read as-is
  - Others: "Unsupported format" or base64 preview

---

### 3.3 Search Window (Full Right Pane View)

**Trigger:** Topbar search input (Enter or search icon click) with query term

**Layout:**
- Header:
  - Row 1: Search input (full-width) + clear/close button
  - Row 2: Filters inline: [Group ▼] [Project ▼] Top-K [1 ←→ 20, default 5]
- Body:
  - Results list (dense rows) or empty state / loading state
  - Footer: pagination or "Load more" button

**Search Input:**
```
Query: [_________________]  [×]
```
- Hint text: "Enter search query…"
- On change: debounce 300ms, show instant suggestions (recent searches, top documents)
- On Enter: full search with filters applied

**Filters:**
```
Group: [All groups ▼]  Project: [All projects ▼]  Top-K: [5 ▼]
```
- Group dropdown: fetch from current user's groups (or all if admin); default "All groups"
- Project dropdown: fetch projects within selected group (or all projects if admin); default "All projects"
- Top-K slider: 1–20, default 5 (controls number of results returned)
  - Label: "Top-K: 5"
  - Render as: input[type=range] with labels

**Result Row Spec:**
```
[Score bar]  Filename | Snippet | Project/Group | Chunk # | [open]
```

- **Score bar**: vertical bar or horizontal gradient (left-aligned or inline)
  - Width: 30px or inline percentage (e.g., "87%")
  - Color: gradient from --color-indigo-500 to --muted based on score (0–100)
  - Label: "87%"

- **Filename**: bold, flex-grow

- **Snippet**: 200-char excerpt with highlighted query terms
  - Color: --text-muted
  - Format: "…query context excerpt query more context…"

- **Project/Group**: small chips or labels
  - Format: "[project-name] / [group-name]"
  - Color: --text-muted, bg-badge

- **Chunk index**: small grey text
  - Format: "Chunk 3/48"

- **Open button**: icon or link "View" → open document detail pane with this chunk highlighted

**On result click:**
- Highlight source document in left sidebar tree (auto-expand projects/groups if needed)
- Scroll document into view in left tree
- Show toast "Highlighted in sidebar"

**Empty state:**
- "No results found. Try broadening your search or filters."
- Show recent search suggestions or "Search all documents" button

**Loading state:**
- Skeleton rows (3–5 placeholder cards)

---

### 3.4 Real Stats Widget

**Location:** Topbar, between search bar and user badge (optional) or dashboard homepage card

**Display:**
```
📊 Documents: 24 | Chunks: 1,247 | Groups: 3 | Projects: 7 | Storage: 128 MB
```

**Data source:** GET /api/stats
- Returns JSON: `{total_documents, total_chunks, total_groups, total_projects, disk_usage_mb}`
- Fetched on page load and refreshed every 30s

**Styling:**
- Compact, single-line display
- Font size: 12px, color: --text-muted
- Update live: when uploads complete, refresh stats

---

### 3.5 Topbar — Enhanced

**New elements:**
- Stats display (see 3.4)
- User badge: show `admin` or `user` label after username

**Search bar changes:**
- Placeholder: "Search documents…"
- On focus: bg transitions to --color-indigo-500 with 0.08 opacity
- On Enter: go to search results view (right pane)

---

### 3.6 Admin Badge / Role Indicator

**Location:** Topbar, next to user name or in dropdown menu

**Display:**
- Admin: red badge "🔐 Admin"
- Regular user: no badge (or grey "User")

**Used by:**
- Disable/grey delete buttons for non-admins
- Show/hide admin-only modals and actions

---

## 4. Interaction Flows (V4 Enhancements)

### 4.1 Upload file → Progress → Done → Auto-index status

1. Click Upload in project view
2. Select file(s); show progress bar per file: "Uploading… 45%"
3. After upload: show "Storing… → Chunking… → Embedding…" progress labels
4. On server: verify file on disk, create rag_chunks rows, set indexed=true
5. In UI: show "Indexing…" yellow chip; poll GET /api/documents/{doc_id} every 3s
6. When indexed=true: remove chip, show green check, toast "File indexed (48 chunks)"
7. Document appears in list with current date

**Error handling:**
- If upload fails: show red error row with retry button
- If chunking fails: show "Chunking failed" + retry; revert indexed to false
- Detailed error message in toast: "Upload failed: [reason]"

---

### 4.2 View document details

1. Click document row (not bin icon) in project view
2. Detail pane expands below table
3. Shows: filename, size, type, indexed status, chunk count, uploaded_by, date
4. Scrollable raw text preview (max 300px height)
5. Click same row again → collapse detail pane
6. Click different row → replace expanded detail (collapse previous, expand new)

**Edge cases:**
- If file not found on disk: show "File not found" in preview area
- If mime_type not supported: show "Preview not available"

---

### 4.3 Search documents

1. User types query in topbar search bar; debounce 300ms shows suggestions
2. Press Enter → right pane switches to search results view
3. Show filters: [Group] [Project] [Top-K slider]
4. Execute search against Haystack with selected filters
5. Display results ranked by relevance score
6. Click result → highlight source document in left tree + expand detail pane in right
7. Click X button → return to project view

**Faceted search:**
- Change group filter → rerun search within that group only
- Change project filter → rerun search within that project
- Change top_k slider (1–20) → rerun search, show/hide results dynamically

---

### 4.4 Drag document to new project

1. In project view, user hovers over document row → drag handle (⋮⋮) becomes visible with cursor:grab
2. Mouse down on drag handle → opacity 0.5, cursor:grabbing, start drag
3. Drag over target project row in left sidebar → project row highlights (light bg)
4. Release → call PATCH /api/documents/{doc_id}/move {project_id: newProjectId}
5. On success:
   - Remove document from old project row in table
   - Add to new project row in table (or refresh list)
   - Highlight new project row in tree
   - Show toast: "Moved [filename] to [new project name]"
6. On error: show red toast "Move failed: [reason]"

**Visual feedback:**
- Dragging: row opacity 0.5, cursor:grabbing
- Dragover: target project row gets dashed border or bg highlight
- Drop zone: show project name briefly in tooltip
- Undo (optional): toast with undo link (24s window)

---

### 4.5 Delete document (admin only)

1. In project view, click bin icon 🗑 on document row
   - **Admin:** icon is red (#ef4444), cursor:pointer
   - **Non-admin:** icon is grey (#d1d5db), cursor:not-allowed, title="Admin only"
2. **If admin:** show inline confirm state: "Delete document.pdf? [✓ Delete] [✗ Cancel]"
3. Click ✓ Delete:
   - Show spinner on button
   - Call DELETE /api/documents/{doc_id}
   - On success: remove row from table, show toast "Deleted document.pdf"
   - On error: show red toast "Delete failed: [reason]"
4. Click ✗ Cancel: revert to normal row

**If non-admin:** no action on click, show tooltip "Admin only"

---

## 5. New Backend Endpoints (V4)

### 5.1 GET /api/stats
Returns real DB counts and storage usage.

**Response:**
```json
{
  "total_documents": 24,
  "total_chunks": 1247,
  "total_groups": 3,
  "total_projects": 7,
  "disk_usage_mb": 128.5
}
```

**Logic:**
- Query DB for counts (GROUP BY aggregation)
- Calculate disk usage: sum of file_size from rag_documents (or du -sh on STORAGE path)
- Apply user visibility filters (if non-admin, only count accessible documents)

---

### 5.2 PATCH /api/documents/{doc_id}/move
Move a document to a new project.

**Request:**
```json
{
  "project_id": 3
}
```

**Response:**
```json
{
  "doc_id": 1,
  "filename": "example.pdf",
  "project_id": 3,
  "indexed": true,
  "message": "Document moved"
}
```

**Logic:**
1. Check auth: is_admin OR uploaded_by == current_user else return 403
2. Fetch document by doc_id
3. Verify target project exists and user has access
4. Update rag_documents.project_id = new_project_id
5. Update metadata JSONB in all rag_chunks for this doc:
   - Set project_id and group_id (from new project's group)
6. Return updated document record

---

### 5.3 GET /api/documents/{doc_id}/content
Return extracted text content for a document.

**Response:**
```json
{
  "doc_id": 1,
  "filename": "example.pdf",
  "mime_type": "application/pdf",
  "content": "Full extracted text from document…"
}
```

**Logic:**
1. Fetch document by doc_id
2. Check visibility (user has access via group/project)
3. Read file from stored_path (rag_documents.stored_path or reconstruct from STORAGE)
4. Extract text by mime_type:
   - PDF: pypdf or pdfplumber
   - DOCX: python-docx
   - XLSX: openpyxl or pandas
   - TXT: read as-is
   - Others: return empty or "Unsupported"
5. Return content (truncate if >50KB to avoid huge response)

---

### 5.4 Existing endpoints with auth updates

**DELETE /api/documents/{doc_id}**
- Add check: if not is_admin, return 403 Forbidden
- Response: 204 No Content or 200 with message

**GET /api/documents/{doc_id}**
- Add indexed field to response
- Add haystack_index_id field

---

## 6. CSS Variables & Styling

### 6.1 New CSS tokens
```css
:root {
  /* Colors (inherit from V3) */
  --color-indigo-500: #4f46e5;
  --bg-page: #ffffff;
  --bg-sidebar: #f8fafc;
  --text-default: #111827;
  --text-muted: #6b7280;
  --success: #10b981;
  --danger: #ef4444;
  --warning: #f59e0b;   /* NEW: for "Indexing…" chip */
  --border: rgba(17,24,39,0.06);
  --shadow-subtle: 0 1px 3px rgba(0,0,0,0.08);
  
  /* New status colors */
  --status-indexing-bg: rgba(245,158,11,0.1);    /* Amber light */
  --status-indexing-text: #b45309;               /* Amber dark */
  
  /* Drag-drop feedback */
  --drag-opacity: 0.5;
  --drag-cursor: grabbing;
  --drop-highlight: rgba(79,70,229,0.08);       /* Indigo light */
  
  /* Detail pane */
  --detail-preview-bg: var(--bg-sidebar);
  --detail-max-height: 300px;
}
```

### 6.2 Component styles

**Document list row — hover:**
```css
.doc-row:hover {
  background: var(--bg-sidebar);
  cursor: pointer;
  /* drag-handle becomes visible */
}

.doc-row.dragging {
  opacity: var(--drag-opacity);
  cursor: var(--drag-cursor);
}

.doc-row.dragover {
  border-bottom: 2px dashed var(--color-indigo-500);
  background: var(--drop-highlight);
}

.doc-row.selected {
  border-left: 3px solid var(--color-indigo-500);
  background: #f8fafc;
}
```

**Status chip — "Indexing…":**
```css
.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  background: var(--status-indexing-bg);
  color: var(--status-indexing-text);
  border-radius: 12px;
  font-size: 12px;
  font-weight: 600;
}

.status-chip .spinner {
  width: 12px;
  height: 12px;
  border: 2px solid currentColor;
  border-top-color: transparent;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}
```

**Delete bin icon — role-based:**
```css
.bin-icon {
  cursor: pointer;
  color: var(--danger);
  font-size: 16px;
  transition: opacity 120ms;
}

.bin-icon:hover {
  opacity: 0.8;
}

.bin-icon.disabled {
  cursor: not-allowed;
  color: #d1d5db;
  opacity: 0.6;
}
```

**Detail pane:**
```css
.detail-pane {
  margin-top: 12px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg-page);
}

.detail-preview {
  background: var(--detail-preview-bg);
  max-height: var(--detail-max-height);
  overflow-y: auto;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-family: 'Monaco', 'Courier New', monospace;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-default);
}
```

**Search results:**
```css
.search-result-row {
  display: grid;
  grid-template-columns: 40px 1fr 100px 120px 40px;
  gap: 12px;
  align-items: center;
  padding: 12px;
  border-bottom: 1px solid var(--border);
}

.search-score-bar {
  width: 30px;
  height: 4px;
  background: var(--border);
  border-radius: 2px;
  overflow: hidden;
}

.search-score-bar-fill {
  height: 100%;
  background: linear-gradient(90deg, var(--color-indigo-500), var(--text-muted));
  width: var(--score-percent);
}
```

---

## 7. Data Requirements & Validations

### Document columns (rag_documents)
- `doc_id` (PK)
- `filename`
- `file_size` (in bytes; display as KB)
- `mime_type`
- `stored_path`
- `project_id` (FK → rag_projects)
- `indexed` (BOOLEAN; true after embedding complete)
- `haystack_index_id` (TEXT; nullable, set after indexing)
- `uploaded_by` (INT, FK → rag_users)
- `created_at` (TIMESTAMP)

### Chunk table (rag_chunks)
- `id` (PK)
- `document_id` (FK)
- `chunk_index` (INT)
- `text` (TEXT)
- `metadata` (JSONB; includes project_id, group_id)
- `haystack_id` (TEXT; nullable)

### Stats queries
- Total documents: `SELECT COUNT(*) FROM rag_documents WHERE [visibility filter]`
- Total chunks: `SELECT COUNT(*) FROM rag_chunks WHERE [visibility filter]`
- Disk usage: `SELECT COALESCE(SUM(file_size), 0) FROM rag_documents WHERE [visibility filter]`

---

## 8. Testing & Acceptance Criteria

### T1: Upload PDF → File on disk + chunks indexed
- Upload a PDF file
- Verify file exists in STORAGE
- Verify rows in rag_chunks table
- Verify indexed=true in rag_documents
- Verify "Indexing…" chip shown, then removed on completion

### T2: GET /api/stats → Real DB counts
- Call GET /api/stats
- Verify response has integer counts (not hardcoded)
- Test after adding/deleting documents → counts update

### T3: Search "test" → Results with score, snippet, project/group
- Enter search query in topbar
- View search results with score bars, snippets, project/group labels
- Click result → highlights source document in sidebar

### T4: Drag doc to another project → DB updated, tree refreshes
- Drag document row to another project in left tree
- Verify PATCH /api/documents/{doc_id}/move called
- Verify rag_documents.project_id updated
- Verify rag_chunks.metadata updated with project_id
- Verify toast shown: "Moved to [project name]"

### T5: Doc list shows size in KB
- View document list in project
- Each row shows "512 KB" next to filename

### T6: Bin icon — admin=red/active, non-admin=grey/disabled
- Log in as admin → bin icon red, cursor:pointer
- Log in as regular user → bin icon grey, cursor:not-allowed, title="Admin only"

### T7: Delete with inline confirmation → removed from DB and tree
- Admin clicks bin icon → inline confirm shown: "Delete [filename]? [✓] [✗]"
- Click ✓ → row removed, toast "Deleted [filename]"
- Click ✗ → confirm canceled, row remains

### T8: Click doc row → detail pane with real extracted text
- Click document row → detail pane expands below
- Shows filename, size, type, indexed, chunks, uploaded_by, date
- Shows scrollable raw text (max 300px)
- Click same row again → detail pane collapses

### T9: PATCH /move → 200 + updated record
- Call PATCH /api/documents/1/move {project_id: 2}
- Response: 200 with updated document record
- Verify project_id changed

### T10: DELETE as non-admin → 403
- Non-admin user calls DELETE /api/documents/1
- Response: 403 Forbidden
- Verify document not deleted in DB

---

## 9. Accessibility Notes

- Drag-and-drop: provide keyboard alternative (Ctrl+M to move, then select target)
- Detail pane: screen reader announces expanded state; use `aria-expanded` on row toggle
- Status chips: provide text alternative (not just color) — "Indexing in progress"
- Admin-only controls: use `aria-disabled` and `title` attributes
- Search results: use semantic list (`<ul>`) for results; make score numeric + labeled

---

## 10. Migration & Deployment Notes

### Database schema additions (idempotent)
- Add `indexed`, `haystack_index_id`, `haystack_doc_count`, `uploaded_by`, `checksum` columns to rag_documents
- Create rag_chunks table (if not exists) with proper indexes
- Add indexes on (document_id, chunk_index) and (haystack_id)

### Backend code additions
- Implement GET /api/stats endpoint
- Implement PATCH /api/documents/{doc_id}/move endpoint
- Implement GET /api/documents/{doc_id}/content endpoint
- Update DELETE /api/documents/{doc_id} with admin-only check
- Add text extraction logic (pypdf, python-docx, openpyxl as needed)

### Frontend code additions
- Add detail pane component (collapsible section below doc list)
- Add search results view with filters and score bars
- Add drag-and-drop handlers to document rows
- Add status chips with polling logic
- Add inline delete confirmation UI
- Add real stats widget (topbar or dashboard)
- Add role-based styling (disable non-admin controls)

### Testing approach
- Unit tests for text extraction (various mime types)
- Integration tests for move, delete, stats endpoints
- E2E tests: upload → index → search → drag → delete flow

---

## Appendix: Figma / Design Assets

_(Optional: link to detailed mockups, component library, or live prototype)_

- Detail pane component: collapsible card with metadata grid + scrollable preview
- Search UI: filter bar + result cards with score bars
- Drag-drop visual feedback: opacity change, cursor feedback, drop zone highlight
- Status chip animation: spinner rotation, color coded (amber for indexing)
- Inline delete confirm: replace-in-place pattern, danger-colored actions

---

**End of UX_SPEC_V4.md**

Version: 4.0  
Date: 2026-03-05  
Status: Ready for coding implementation
