# ARCH_RAG_SEARCH.md — Architecture for Document-Scoped RAG Search

**Date:** 2026-03-06  
**Feature:** Backend + Frontend architecture for document-scoped RAG search  
**Status:** Architectural Review Complete

---

## Infrastructure Confirmation

### Haystack (Vector Search)
- **URL:** http://127.0.0.1:8000
- **Endpoint:** POST /documents/search
- **Request format:**
  ```json
  {
    "query": "search text",
    "top_k": 5
  }
  ```
- **Response format:**
  ```json
  {
    "query": "invoice",
    "results": [
      {
        "content": "...chunk text...",
        "score": 0.85,
        "meta": {
          "doc_uuid": "5f50254b-02c6-4b46-9c37-5017c4e766f0",
          "filename": "INV-000012.pdf",
          "project_id": 1
        }
      }
    ]
  }
  ```

### Ollama Embeddings
- **URL:** http://172.17.0.2:11434
- **Endpoint:** POST /api/embeddings
- **Model:** all-minilm:latest (384-dimensional embeddings)
- **Request format:**
  ```json
  {
    "model": "all-minilm:latest",
    "prompt": "text to embed"
  }
  ```
- **Response format:**
  ```json
  {
    "embedding": [
      -0.0962, 0.0777, -0.0213, ...
    ]
  }
  ```

### Database
- **Host:** localhost
- **Port:** 5432
- **Database:** vectordb
- **User:** andrei
- **Password:** PostgressGreenCat1!
- **Table:** rag_documents
  - Columns: doc_id (uuid), stored_path, filename, mime_type, project_id, chunk_count, uploaded_date

### Text Extraction
- **Module:** text_extraction.py
- **Function:** `extract_text(stored_path, mime_type)` → str
- **Supports:** PDF, TXT, DOCX (based on mime_type)

---

## API Schema: POST /api/doc-search

### Endpoint Specification

**Path:** POST /api/doc-search  
**Authentication:** Required (same as existing endpoints)  
**Content-Type:** application/json

### Request Schema

```json
{
  "doc_id": "uuid-string (required)",
  "query": "search query string (required, min 3 chars)"
}
```

### Response Schema (Success: 200)

```json
{
  "status": "success",
  "results": [
    {
      "chunk_text": "...full content of the highest-scoring chunk from Haystack...",
      "fine_passage": "...1-3 sentence match from fine-grained search...",
      "score": 0.85,
      "char_offset": 1234,
      "highlight_start": 45,
      "highlight_end": 120
    },
    {
      "chunk_text": "...",
      "fine_passage": "...",
      "score": 0.72,
      "char_offset": 5678,
      "highlight_start": 10,
      "highlight_end": 95
    }
  ],
  "query": "invoice total",
  "doc_id": "5f50254b-02c6-4b46-9c37-5017c4e766f0"
}
```

### Response Schema (Errors)

**400 Bad Request** — Missing doc_id or query
```json
{
  "status": "error",
  "message": "doc_id and query are required"
}
```

**404 Not Found** — Document not found in database
```json
{
  "status": "error",
  "message": "Document not found"
}
```

**503 Service Unavailable** — Haystack or Ollama unreachable
```json
{
  "status": "error",
  "message": "Vector search service unavailable"
}
```

---

## Backend Implementation: 4-Step Algorithm

### Step 1: Fetch Document Text

**Query database:**
```sql
SELECT stored_path, filename, mime_type FROM rag_documents WHERE doc_id = %s
```

**Extract text:**
```python
from text_extraction import extract_text

full_text = extract_text(stored_path, mime_type)
```

**Error handling:**
- If doc not found → return 404
- If extract fails → return 503 with error message

---

### Step 2: Coarse Search via Haystack

**POST to Haystack:**
```bash
curl -X POST http://127.0.0.1:8000/documents/search \
  -H "Content-Type: application/json" \
  -d '{"query":"invoice total","top_k":10}'
```

**Response:** Get top 10 results from Haystack

**Filter by document:**
```python
# Filter results to ONLY chunks from the selected document
filtered_results = [
    r for r in response['results']
    if r['meta'].get('doc_uuid') == doc_id  # Exact match
       or r['meta'].get('filename') == filename  # Fallback for old docs
]

# Take top 3 by score
top_3 = sorted(filtered_results, key=lambda x: x['score'], reverse=True)[:3]
```

**Fallback logic:**
- If `meta.doc_uuid` doesn't exist in results, fall back to filename match
- This handles old indexed documents that may not have doc_uuid set

**Edge case:** If no results match this document:
```json
{
  "status": "success",
  "results": [],
  "query": "...",
  "doc_id": "..."
}
```

---

### Step 3: Fine-Grained Search (Sentence-Level)

**For each of the top 3 chunks:**

1. **Split chunk into sentences:**
   ```python
   import re
   
   def split_sentences(text, min_length=20):
       # Split on ". " or newline
       sentences = re.split(r'\.[ \n]+|[\n]{2,}', text)
       # Filter short ones
       sentences = [s.strip() for s in sentences if len(s.strip()) >= min_length]
       return sentences
   
   sentences = split_sentences(chunk['content'])
   ```

2. **Embed the query once:**
   ```python
   import requests
   
   def get_embedding(text):
       response = requests.post(
           'http://172.17.0.2:11434/api/embeddings',
           json={
               'model': 'all-minilm:latest',
               'prompt': text
           },
           timeout=30
       )
       return response.json()['embedding']
   
   query_embedding = get_embedding(query)
   ```

3. **Compute cosine similarity for each sentence:**
   ```python
   import numpy as np
   
   def cosine_similarity(a, b):
       a = np.array(a)
       b = np.array(b)
       return np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))
   
   sentence_scores = {}
   for sentence in sentences:
       sent_emb = get_embedding(sentence)
       sim = cosine_similarity(query_embedding, sent_emb)
       sentence_scores[sentence] = sim
   ```

4. **Find highest-scoring sentence:**
   ```python
   top_sentence = max(sentence_scores.items(), key=lambda x: x[1])
   fine_passage = top_sentence[0]
   fine_score = top_sentence[1]
   ```

---

### Step 4: Find Character Offset in Full Document

**Search for fine_passage in full_text:**
```python
char_offset = full_text.find(fine_passage)

if char_offset == -1:
    # Not found exactly — find approximate position
    # Search for first 20 chars of passage
    prefix = fine_passage[:20]
    char_offset = full_text.find(prefix)
    if char_offset == -1:
        # Still not found — use approximate offset from chunk position
        char_offset = full_text.find(chunk_text) + chunk_text.find(fine_passage)

highlight_start = 0  # Offset within chunk_text
highlight_end = len(fine_passage)
```

---

## Frontend Implementation: Search & Highlight

### Function: performDocSearch(docId, query)

```javascript
async function performDocSearch(docId, query) {
  const resultsDiv = document.getElementById('rag-doc-search-results');
  const input = document.getElementById('rag-search-input');
  
  // Validate
  if (!query.trim()) {
    resultsDiv.innerHTML = '<div style="color:var(--muted)">Enter a search query</div>';
    return;
  }
  
  // Show spinner
  resultsDiv.innerHTML = '<div style="text-align:center;color:var(--muted)">Searching...</div>';
  
  try {
    // Call backend
    const res = await api('/api/doc-search', {
      method: 'POST',
      body: JSON.stringify({ doc_id: docId, query: query })
    });
    
    if (!res.results || res.results.length === 0) {
      resultsDiv.innerHTML = '<div style="color:var(--muted)">No results found. Try a different query.</div>';
      return;
    }
    
    // Render results
    resultsDiv.innerHTML = res.results.map((r, i) => {
      const scorePercent = Math.round(r.score * 100);
      const badgeColor = r.score > 0.7 ? '#10b981' : (r.score > 0.4 ? '#f59e0b' : '#ef4444');
      const passage = (r.fine_passage || '').substring(0, 120);
      
      return `
        <div class="rag-result-card">
          <div>
            <span class="rag-relevance-badge" style="background:${badgeColor}">🔖 ${scorePercent}%</span>
            <span class="rag-passage">"${passage.replace(/"/g, '&quot;')}"</span>
          </div>
          <button 
            class="rag-jump-button" 
            onclick="jumpToResult(${i},'${r.char_offset}','${r.fine_passage.replace(/"/g, '\\"')}')"
          >
            Jump to
          </button>
        </div>
      `;
    }).join('');
    
  } catch (e) {
    resultsDiv.innerHTML = `<div style="color:#ef4444">Error: ${esc(e.message)}</div>`;
  }
}
```

### Function: jumpToResult(index, charOffset, passage)

```javascript
function jumpToResult(index, charOffset, passage) {
  const previewDiv = document.getElementById('doc-content-preview');
  if (!previewDiv) return;
  
  // Remove previous marks
  previewDiv.querySelectorAll('mark').forEach(m => {
    const parent = m.parentNode;
    while (m.firstChild) {
      parent.insertBefore(m.firstChild, m);
    }
    parent.removeChild(m);
  });
  
  // Find passage in preview text and highlight
  const text = previewDiv.textContent;
  const idx = text.indexOf(passage);
  
  if (idx !== -1) {
    // Highlight by wrapping passage in <mark> tag
    const before = text.substring(0, idx);
    const during = text.substring(idx, idx + passage.length);
    const after = text.substring(idx + passage.length);
    
    previewDiv.textContent = '';
    previewDiv.appendChild(document.createTextNode(before));
    
    const mark = document.createElement('mark');
    mark.textContent = during;
    mark.style.background = '#ffff00';
    mark.style.padding = '2px';
    previewDiv.appendChild(mark);
    
    previewDiv.appendChild(document.createTextNode(after));
    
    // Scroll mark into view
    mark.scrollIntoView({ behavior: 'smooth', block: 'center' });
  } else {
    // Fallback: scroll to approximate position
    previewDiv.scrollTop = (charOffset / previewDiv.textContent.length) * previewDiv.scrollHeight;
  }
}
```

---

## Database Schema (no changes needed)

**Table: rag_documents** (existing)
```sql
CREATE TABLE rag_documents (
  doc_id UUID PRIMARY KEY,
  project_id INT,
  filename VARCHAR(255),
  mime_type VARCHAR(50),
  stored_path VARCHAR(500),
  chunk_count INT,
  uploaded_date TIMESTAMP,
  ...
);
```

The endpoint uses only: doc_id (lookup), stored_path, filename, mime_type.

---

## Error Handling & Edge Cases

| Case | Handling |
|------|----------|
| doc_id not found | 404 "Document not found" |
| query is empty | 400 "query required" |
| query < 3 chars | 400 "query too short" |
| Haystack down | 503 "Vector search unavailable" |
| Ollama down | 503 "Embedding service unavailable" |
| No results match doc | 200 with empty results array |
| Extract fails (corrupt PDF) | 503 "Failed to extract document text" |
| Fine passage not found in full text | Use approximate char_offset from chunk position |

---

## Performance Notes

1. **Haystack top_k:** Set to 10 to get enough chunks for filtering
2. **Fine-grained: top 3 chunks only** → limit Ollama calls
3. **Sentence splitting:** Min 20 chars to avoid single-word results
4. **Embedding cache** (optional future): Cache query embeddings for repeated searches
5. **Timeout:** Set 30s timeout on Ollama requests (embedding can be slow)

---

## API Call Examples (for testing)

### Test Coarse Search (Haystack)
```bash
curl -X POST http://127.0.0.1:8000/documents/search \
  -H "Content-Type: application/json" \
  -d '{"query":"invoice total","top_k":10}'
```

### Test Embedding (Ollama)
```bash
curl -X POST http://172.17.0.2:11434/api/embeddings \
  -H "Content-Type: application/json" \
  -d '{"model":"all-minilm:latest","prompt":"invoice total"}'
```

### Test New Endpoint (once implemented)
```bash
curl -X POST http://127.0.0.1:8001/api/doc-search \
  -H "Content-Type: application/json" \
  -d '{
    "doc_id":"5f50254b-02c6-4b46-9c37-5017c4e766f0",
    "query":"invoice total"
  }'
```

---

## Haystack Meta Schema Confirmation

**CONFIRMED:** Haystack meta contains:
- `doc_uuid` ✓ — UUID of the document (for filtering)
- `filename` ✓ — Original filename (fallback filter)
- `project_id` ✓ — Project ID

**Note:** Old documents indexed before the UUID field was added may only have `filename`. Fallback logic handles this.

---

## Integration Points

1. **app.py:** Add `/api/doc-search` endpoint (FastAPI route)
2. **text_extraction.py:** Already has `extract_text(path, mime_type)` — use as-is
3. **showDetail():** Call `performDocSearch()` from detail pane search button
4. **No database schema changes** needed
5. **No Haystack reindexing** needed (UUID is already in meta)

---

## Testing Checklist

- [ ] Haystack returns results with doc_uuid in meta
- [ ] Ollama embeddings respond in < 5s per call
- [ ] Fine passage is always found in full text (or approximate offset works)
- [ ] Search results are relevance-ordered and limited to 3
- [ ] "Jump to" highlight and scroll work in preview div
- [ ] Error responses follow spec (400/403/404/503)
- [ ] Search is scoped to doc_id only (no global results)
- [ ] Empty results handled gracefully

---

## Success Criteria

- [ ] New endpoint at POST /api/doc-search
- [ ] 4-step algorithm implemented correctly
- [ ] Fine-grained search working (sentence-level, not chunks)
- [ ] Character offset accurate for highlighting
- [ ] Frontend calls endpoint and renders results
- [ ] "Jump to" scrolls and highlights in text preview
- [ ] All error cases handled
- [ ] No database schema changes
