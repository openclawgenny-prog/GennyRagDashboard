# PM_PHASE_1_2_COMPLETE.md — UX & Architecture Design Delivered

**Date:** 2026-03-06  
**Time:** Phase 1 & 2 Complete (Design + Architecture)  
**Status:** Ready for Phase 3 (Implementation)

---

## Deliverables Completed

### Phase 1: UX Design ✅
**File:** `/home/andrei/.openclaw/workspace/services/GennyRagDashboard/UX_SPEC_RAG_SEARCH.md`

**What's in it:**
- Current state analysis (split-pane layout — WRONG)
- New design specification (full-width detail pane with RAG search below text preview)
- Component specs: metadata, content preview, search input, result cards
- Relevance color-coding (green >70%, amber 40-70%, red <40%)
- "Jump to" behavior: scroll + highlight with `<mark>` tag
- CSS classes and styling notes
- Interaction flow and success criteria

**Key UX Changes:**
1. **Remove** RAG search from split-pane position next to detail pane
2. **Move** RAG search INTO detail pane, BELOW content preview
3. **Add** "Jump to" buttons that scroll and highlight passages
4. **Scope** search to selected document only (not global)

---

### Phase 2: Architecture ✅
**File:** `/home/andrei/.openclaw/workspace/services/GennyRagDashboard/ARCH_RAG_SEARCH.md`

**What's in it:**
- Confirmed Haystack API schema (POST /documents/search response includes doc_uuid, filename, project_id in meta)
- Confirmed Ollama embeddings API (POST /api/embeddings, returns 384-dim float array)
- Complete 4-step backend algorithm:
  1. Fetch document text from DB via stored_path + extract using text_extraction.py
  2. Coarse search via Haystack (top 10), filter by doc_uuid, take top 3
  3. Fine-grained search using Ollama embeddings (sentence-level cosine similarity)
  4. Find char_offset in full text for "Jump to" highlighting
- Complete `POST /api/doc-search` endpoint spec (request/response schemas)
- Frontend implementation pseudo-code: performDocSearch() + jumpToResult()
- Error handling (400/404/503)
- No database schema changes needed
- Haystack meta already contains doc_uuid (confirmed)

**Key Technical Details:**
- Ollama embedding model: all-minilm:latest (384 dimensions)
- Sentence splitting: split on ". " or "\n", min 20 chars
- Top K from Haystack: 10 (coarse), then filter to doc_id, then take 3
- Cosine similarity: NumPy dot product of normalized vectors
- Fine passage: single highest-scoring sentence from top chunk
- Character offset: find passage in full text, fallback to chunk position

---

## Current State (Pre-Implementation)

### App Status
- **Running at:** http://127.0.0.1:8001
- **Infrastructure:** All confirmed operational
  - Haystack: http://127.0.0.1:8000 ✓
  - Ollama: http://172.17.0.2:11434 ✓
  - PostgreSQL: localhost:5432 ✓
  - text_extraction.py: Available ✓

### Current Layout (SCREENSHOT EVIDENCE)
- **Document detail pane:** Shows metadata + content preview
- **RAG search pane:** Currently positioned NEXT TO detail pane (split layout)
- **Issue:** RAG search is NOT scoped to document; needs to move INSIDE detail pane

### Code Files to Modify (Phase 3)
- `app.py` (1066 lines) — Add `/api/doc-search` endpoint + modify HTML/JS
- No new files needed
- No database migrations needed

---

## Next Steps: Phase 3 Implementation

**What the Coding Engineer will do:**

1. **Backend: Add POST /api/doc-search endpoint**
   - Implement 4-step algorithm from ARCH_RAG_SEARCH.md
   - Connect to DB, Haystack, Ollama, text_extraction
   - Return proper JSON schema
   - Handle errors

2. **Frontend: Update HTML/JS in app.py**
   - Remove old RAG search split-pane section (around line 241-252)
   - Add new RAG search section inside detail pane (below content preview)
   - Implement performDocSearch() function
   - Implement jumpToResult() function
   - Wire up search button onclick

3. **Testing**
   - Test endpoint with curl
   - Test frontend: select doc, search, see results
   - Test "Jump to": verify scroll + highlight
   - Test relevance color-coding
   - Test error cases

4. **Verification**
   - App restart: `fuser -k 8001/tcp; sleep 2; nohup python3 -m uvicorn app:app --port 8001 > /tmp/rag-dashboard.log 2>&1 &`
   - Browser test with agent-browser

---

## Success Criteria for Implementation

- [ ] RAG search pane removed from split layout
- [ ] RAG search section appears inside detail pane, below text preview
- [ ] Search is scoped to selected document only
- [ ] Fine-grained passage returned (sentence-level, not full chunk)
- [ ] "Jump to" scrolls and highlights in text preview
- [ ] Relevance scores shown with color coding (green/amber/red)
- [ ] All 5 integration tests pass with browser evidence (Phase 4)

---

## Files Created by PM (Ready for Handoff)

1. **UX_SPEC_RAG_SEARCH.md** — Complete UX design specification
2. **ARCH_RAG_SEARCH.md** — Complete architectural specification
3. **PM_TASK_BRIEF.md** — Initial project brief
4. **PM_PHASE_1_2_COMPLETE.md** — This document

All files are in `/home/andrei/.openclaw/workspace/services/GennyRagDashboard/`

---

## Handoff to Coding Engineer

The coding engineer should:
1. Read UX_SPEC_RAG_SEARCH.md first (understand the design)
2. Read ARCH_RAG_SEARCH.md (understand the implementation)
3. Implement both backend and frontend following the specs
4. Test with curl and agent-browser
5. Report back when Phase 3 is complete

**Expected deliverables from coding:**
- Modified app.py with new endpoint + frontend code
- Endpoint working (test via curl)
- UI reflecting new design
- "Jump to" functionality working

---

## Contact & Questions

If the coding engineer needs clarification:
- Check the .md files (they're detailed)
- Architecture has code examples and curl test commands
- UX spec has ASCII mockups and component specs

---

**Phase 1 & 2 Status: ✅ COMPLETE**  
**Ready for Phase 3: Implementation**  
**Next: Spawn coding-engineer subagent with both specs**
