# UX_SPEC_RAG_SEARCH.md — Document-Scoped RAG Search

**Date:** 2026-03-06  
**Feature:** Move RAG search from split-pane layout into document detail pane  
**Status:** Design Complete

---

## Current State (WRONG)

**Layout:** Split-pane with document details on left, RAG search panel on right
```
┌─────────────────────────────────────┬──────────────────────────────┐
│  Document Details (LEFT)            │  RAG Search (RIGHT) — WRONG! │
│  ┌──────────────────────────────┐   │  ┌──────────────────────────┐ │
│  │ Filename: INV-000012.pdf     │   │  │ RAG SEARCH               │ │
│  │ Type: application/pdf        │   │  │ [Search input    ] [Btn] │ │
│  │ Chunks: 0                    │   │  │                          │ │
│  │ Uploaded by: user4           │   │  │ Results: None yet       │ │
│  │                              │   │  │                          │ │
│  │ CONTENT PREVIEW              │   │  │                          │ │
│  │ ┌──────────────────────────┐ │   │  │                          │ │
│  │ │ Crafted with ease using  │ │   │  │                          │ │
│  │ │ Visit to create truly     │ │   │  │                          │ │
│  │ │ professional invoices...  │ │   │  │                          │ │
│  │ │ [scrollable, max 300px]   │ │   │  │                          │ │
│  │ └──────────────────────────┘ │   │  └──────────────────────────┘ │
│  └──────────────────────────────┘   │                                │
└─────────────────────────────────────┴──────────────────────────────┘
```

**Problems:**
- RAG search is NOT scoped to selected document only — it searches globally
- Positioned as a separate pane (wastes horizontal space)
- No "Jump to" functionality to highlight results in the text preview

---

## New Design (CORRECT)

**Layout:** Full-width detail pane with RAG search section BELOW text preview

```
┌────────────────────────────────────────────────────────────────────┐
│  📋 Document Details View (FULL WIDTH)                         [✕] │
├────────────────────────────────────────────────────────────────────┤
│                                                                    │
│  Filename: INV-000012.pdf | Size: 65 KB | Type: PDF | Chunks: 1 │
│  Uploaded: 2026-03-05 21:29 | Status: ✓ Indexed                 │
│                                                                    │
│  ─────────────────────────────────────────────────────────────   │
│  📄 CONTENT PREVIEW (scrollable, max-height: 300px, border)      │
│  ─────────────────────────────────────────────────────────────   │
│                                                                    │
│  Crafted with ease using                                          │
│  Visit to create truly professional invoices ...                  │
│                                                                    │
│  [Long scrollable text content...]                                │
│  [Highlighted passages appear here with <mark> tag]              │
│                                                                    │
│  ─────────────────────────────────────────────────────────────   │
│  🔍 RAG SEARCH IN THIS DOCUMENT (NEW SECTION)                    │
│  ─────────────────────────────────────────────────────────────   │
│                                                                    │
│  [Search query input field          ] [Search Button]             │
│                                                                    │
│  Results:                                                         │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │ 🔖 87% — "...highlighted passage from the document..."     │  │
│  │         [Jump to] button → scrolls & highlights above      │  │
│  │                                                             │  │
│  │ 🔖 72% — "...another matching sentence here..."            │  │
│  │         [Jump to]                                           │  │
│  │                                                             │  │
│  │ 🔖 45% — "...weak match here..."                           │  │
│  │         [Jump to]                                           │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                    │
└────────────────────────────────────────────────────────────────────┘
```

---

## Component Specifications

### 1. Metadata Row (unchanged)
```
[Filename] | [Size] | [Type] | [Chunks] | [Uploaded date]
```
- Single line, read-only
- Right-align delete button if admin

### 2. Content Preview Section
- **Label:** "📄 CONTENT PREVIEW"
- **Container:** 
  - max-height: 300px
  - overflow-y: auto (scrollable)
  - border: 1px solid var(--border)
  - border-radius: var(--r)
  - padding: 10px
  - background: var(--card)
  - ID: `doc-content-preview` (for targeting on "Jump to")
- **Content:** Full extracted document text
- **On "Jump to" click:** 
  - Text is searched for passage text
  - Passage wrapped in `<mark>` tag with yellow highlight
  - Container scrolls to bring mark into view
  - Previous marks removed before new one added

### 3. Divider
```
─────────────────────────────────────────────────────
🔍 RAG SEARCH IN THIS DOCUMENT
─────────────────────────────────────────────────────
```
- Gray horizontal line (border-bottom)
- Text: "🔍 RAG SEARCH IN THIS DOCUMENT"
- Font-size: 12px
- Font-weight: 600
- Color: var(--muted)
- Margin: 12px 0

### 4. Search Input & Button
```
┌─────────────────────────┐ ┌──────────┐
│ [placeholder text]      │ │ Search   │
└─────────────────────────┘ └──────────┘
```
- **Input field:**
  - placeholder: "Type search query (e.g., 'invoice total')..."
  - flex: 1
  - padding: 8px 10px
  - border: 1px solid var(--border)
  - border-radius: 4px
  - font-size: 13px
- **Search Button:**
  - background: var(--p) (primary blue)
  - color: #fff
  - border: none
  - border-radius: 4px
  - padding: 8px 12px
  - font-weight: 600
  - cursor: pointer
  - On click: call `performDocSearch(docId, query)`

### 5. Results Area
- **Container:**
  - border: 1px solid var(--border)
  - border-radius: 4px
  - padding: 8px
  - max-height: 250px
  - overflow-y: auto
  - background: var(--sidebar)
  - ID: `rag-doc-search-results` (for appending results)

### 6. Result Card (each result)
```
┌──────────────────────────────────────────────────────────────────┐
│ 🔖 87%  "...the extracted fine_passage text appears here..."     │
│         [Jump to]                                                 │
└──────────────────────────────────────────────────────────────────┘
```

- **Container per result:**
  - padding: 8px
  - margin-bottom: 8px
  - border: 1px solid var(--border)
  - border-radius: 4px
  - background: var(--card)
  - transition: background 0.2s

- **Relevance Badge (🔖):**
  - Display: inline-block
  - Font-weight: 700
  - Font-size: 13px
  - Color: #fff
  - Padding: 2px 6px
  - Border-radius: 3px
  - Margin-right: 6px
  - **Color coding:**
    - **Green:** score > 70% (`#10b981`)
    - **Amber:** 40% ≤ score ≤ 70% (`#f59e0b`)
    - **Red:** score < 40% (`#ef4444`)

- **Passage text:**
  - display: inline
  - font-style: italic
  - color: var(--text)
  - font-size: 12px
  - line-height: 1.4
  - Max 120 chars with ellipsis (truncate long passages for preview)

- **"Jump to" Button:**
  - display: block (or float: right)
  - margin-top: 6px
  - padding: 4px 8px
  - background: var(--p) (blue)
  - color: #fff
  - border: none
  - border-radius: 3px
  - font-size: 11px
  - cursor: pointer
  - On click: 
    1. Find `fine_passage` text in `doc-content-preview`
    2. Wrap it in `<mark style="background:yellow;padding:2px">` tag
    3. Scroll container to bring mark into view
    4. Remove previous marks first

---

## Interaction Flow

1. **User selects document** → Detail pane opens
2. **User sees:** Metadata + Content Preview + RAG Search section
3. **User types query** → e.g., "invoice total"
4. **User clicks Search** → 
   - Call `POST /api/doc-search` with `{ doc_id, query }`
   - Show spinner in results area
5. **Backend returns:**
   ```json
   {
     "results": [
       {
         "fine_passage": "Total $2,139.00",
         "score": 0.87,
         "char_offset": 1234
       },
       ...
     ]
   }
   ```
6. **Frontend renders results** with color-coded badges
7. **User clicks "Jump to"** →
   - Scroll content preview to char_offset (or search for passage text)
   - Highlight with `<mark>` yellow
   - Scroll into view

---

## CSS Notes

### New CSS Classes
```css
.rag-search-section {
  padding: 12px;
  border-top: 1px solid var(--border);
  margin-top: 12px;
}

.rag-search-divider {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 12px 0;
  color: var(--muted);
  font-weight: 600;
  font-size: 12px;
}

.rag-search-divider::before,
.rag-search-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--border);
}

.rag-result-card {
  padding: 8px;
  margin-bottom: 8px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--card);
  transition: background 0.2s ease;
}

.rag-result-card:hover {
  background: var(--sidebar);
}

.rag-relevance-badge {
  display: inline-block;
  font-weight: 700;
  font-size: 13px;
  padding: 2px 6px;
  border-radius: 3px;
  color: #fff;
  margin-right: 6px;
}

.rag-relevance-badge.green {
  background: #10b981;
}

.rag-relevance-badge.amber {
  background: #f59e0b;
}

.rag-relevance-badge.red {
  background: #ef4444;
}

.rag-passage {
  font-style: italic;
  color: var(--text);
  font-size: 12px;
  line-height: 1.4;
  word-break: break-word;
}

.rag-jump-button {
  margin-top: 6px;
  padding: 4px 8px;
  background: var(--p);
  color: #fff;
  border: none;
  border-radius: 3px;
  font-size: 11px;
  cursor: pointer;
  transition: opacity 0.2s;
}

.rag-jump-button:hover {
  opacity: 0.9;
}

mark {
  background: #ffff00;
  padding: 2px;
  border-radius: 2px;
}
```

---

## Behavior Notes

1. **Search is scoped to doc_id** — only this document's chunks are searched
2. **Fine-grained passage** — result shows the best sentence/phrase, not the full chunk
3. **"Jump to" highlight** — yellow mark, scrolls into view automatically
4. **No results** — display "No results found. Try a different query."
5. **Loading state** — show spinner while fetching results
6. **Error handling** — show error message if backend fails (red text)
7. **Clear button** (optional) — button to clear all results and search field

---

## Success Criteria
- [ ] RAG search pane removed from split layout
- [ ] RAG search appears INSIDE detail pane below content preview
- [ ] Search is scoped to selected document only
- [ ] Results show fine_passage (sentence-level, not chunk)
- [ ] Relevance badge color-coded (green/amber/red)
- [ ] "Jump to" scrolls and highlights in content preview
- [ ] Layout responsive (doesn't break on smaller screens)
- [ ] Placeholder text is helpful and clear
