"""GennyRagDashboard v4"""
import json, os, uuid, hashlib, threading, time
from typing import Optional
from datetime import datetime
import psycopg2, psycopg2.extras, bcrypt, requests
from fastapi import FastAPI, Request, Form, UploadFile, File, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from itsdangerous import URLSafeSerializer, BadSignature
from starlette.middleware.base import BaseHTTPMiddleware
from text_extraction import extract_text

# ── Chunking helper ────────────────────────────────────────────────────────
def chunk_text(text, chunk_size=2000, overlap=200):
    """Split text into overlapping chunks.
    
    Args:
        text: Input text to chunk
        chunk_size: Size of each chunk in characters (approx 500 tokens)
        overlap: Overlap between consecutive chunks in characters
    
    Returns:
        List of text chunks
    """
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += chunk_size - overlap
        if start >= len(text):
            break
    return chunks if chunks else [text]  # Return at least the full text

SECRET = "my_secret_key_12345"
signer = URLSafeSerializer(SECRET, salt="session")
DB_DSN = "host=localhost port=5432 dbname=vectordb user=andrei password=PostgressGreenCat1! options='-c search_path=ringorag,public'"
HAYSTACK = "http://127.0.0.1:8000"
STORAGE = "/mnt/data_disk/data/rag-docs/originals"
os.makedirs(STORAGE, exist_ok=True)

app = FastAPI()

# ── DB ─────────────────────────────────────────────────────────────────────
def get_conn():
    return psycopg2.connect(DB_DSN, cursor_factory=psycopg2.extras.RealDictCursor)

def serial(obj):
    if isinstance(obj, dict): return {k: serial(v) for k,v in obj.items()}
    if isinstance(obj, list): return [serial(i) for i in obj]
    if hasattr(obj, 'isoformat'): return obj.isoformat()
    if hasattr(obj, 'hex'): return str(obj)  # UUID
    return obj

# ── Auth ───────────────────────────────────────────────────────────────────
def get_user(request: Request):
    token = request.cookies.get("session")
    if not token: return None
    try: uid = signer.loads(token)
    except BadSignature: return None
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT u.id,u.username,u.is_admin,u.api_key, COALESCE(json_agg(json_build_object('id',g.id,'name',g.name)) FILTER (WHERE g.id IS NOT NULL),'[]') AS groups FROM ringorag.rag_users u LEFT JOIN ringorag.rag_user_groups_new ug ON ug.user_id=u.id LEFT JOIN ringorag.rag_groups g ON g.id=ug.group_id WHERE u.id=%s GROUP BY u.id", (uid,))
    row = cur.fetchone(); conn.close()
    if not row: return None
    row = dict(row)
    row['groups'] = row['groups'] if isinstance(row['groups'], list) else json.loads(row['groups'])
    return row

def haystack_headers(user):
    """Return headers dict with X-API-Key for Haystack calls."""
    key = (user or {}).get("api_key", "")
    return {"X-API-Key": key} if key else {}

def set_session(response, user_id):
    response.set_cookie("session", signer.dumps(user_id), httponly=False, samesite="lax")

def allowed_project_ids(user):
    if user['is_admin']: return None  # None = all
    group_ids = [g['id'] for g in user['groups']]
    if not group_ids: return []
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT DISTINCT project_id FROM ringorag.rag_project_groups WHERE group_id=ANY(%s)", (group_ids,))
    rows = cur.fetchall(); conn.close()
    return [r['project_id'] for r in rows]

# ── sync admin from config ─────────────────────────────────────────────────
def sync_admin():
    try:
        cfg_path = os.path.join(os.path.dirname(__file__), 'config.json')
        cfg = json.load(open(cfg_path))
        adm = cfg.get('admin', cfg)
        username = adm.get('username','admin')
        pw = adm.get('password','admin')
        pw_hash = bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()
        conn = get_conn(); cur = conn.cursor()
        cur.execute("INSERT INTO ringorag.rag_users(username,password_hash,is_admin) VALUES(%s,%s,TRUE) ON CONFLICT(username) DO UPDATE SET is_admin=TRUE", (username, pw_hash))
        conn.commit(); conn.close()
    except Exception as e:
        print("sync_admin error:", e)
sync_admin()

# ── HTML ───────────────────────────────────────────────────────────────────
LOGIN_HTML = """<!DOCTYPE html><html><head><meta charset=UTF-8><title>RAG Login</title>
<style>
:root{--p:#4f46e5;--bg:#f8fafc;--card:#fff;--text:#111827;--muted:#6b7280;--border:rgba(17,24,39,.1);--r:8px}
*{box-sizing:border-box;margin:0;padding:0}body{font:14px system-ui,Arial;background:var(--bg);color:var(--text);display:flex;align-items:center;justify-content:center;min-height:100vh}
.card{background:var(--card);border:1px solid var(--border);border-radius:var(--r);padding:32px;width:320px;box-shadow:0 4px 16px rgba(0,0,0,.08)}
h2{color:var(--p);font-size:18px;margin-bottom:24px;text-align:center}
label{display:block;font-size:12px;color:var(--muted);margin-bottom:4px;margin-top:12px}
input{width:100%;padding:8px 10px;border:1px solid var(--border);border-radius:6px;font-size:13px;outline:none}
input:focus{border-color:var(--p)}
button{width:100%;margin-top:20px;padding:9px;background:var(--p);color:#fff;border:none;border-radius:6px;font-size:13px;font-weight:600;cursor:pointer}
button:hover{opacity:.9}
</style></head>
<body><form method=post action=/login class=card>
<h2>🗄️ RAG Dashboard</h2>
<label>Username</label><input name=username required autofocus>
<label>Password</label><input type=password name=password required>
<button>Sign In</button>
</form></body></html>"""

DASH_HTML = """<!DOCTYPE html><html><head><meta charset=UTF-8><title>RAG Dashboard</title>
<style>
:root{--p:#4f46e5;--bg:#fff;--sidebar:#f8fafc;--card:#fff;--text:#111827;--muted:#6b7280;--success:#10b981;--danger:#ef4444;--border:rgba(17,24,39,.10);--shadow:0 1px 3px rgba(0,0,0,.08);--sw:280px;--th:52px;--font:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;--r:6px}
*{box-sizing:border-box;margin:0;padding:0}
body{font:13.5px/1.4 var(--font);background:var(--bg);color:var(--text);display:flex;flex-direction:column;height:100vh;overflow:hidden}
/* Topbar */
#topbar{height:var(--th);background:#fff;border-bottom:1px solid var(--border);display:flex;align-items:center;padding:0 16px;gap:12px;position:sticky;top:0;z-index:100;flex-shrink:0}
#logo{font-weight:700;font-size:15px;color:var(--p);white-space:nowrap}
#search-input{flex:1;padding:7px 12px;border:1px solid var(--border);border-radius:20px;font-size:13px;outline:none;background:#f8fafc}
#search-input:focus{border-color:var(--p);background:#fff}
#user-badge{font-size:12px;color:var(--muted);white-space:nowrap}
#gear-btn{cursor:pointer;font-size:18px;padding:4px 8px;border-radius:4px;border:none;background:none;display:__GEAR__}
#logout-btn{font-size:12px;color:var(--p);text-decoration:none;white-space:nowrap;padding:4px 8px;border-radius:4px}
#logout-btn:hover{background:rgba(79,70,229,.08)}
/* Layout */
#body{display:flex;flex:1;overflow:hidden}
/* Sidebar */
#sidebar{width:var(--sw);min-width:var(--sw);background:var(--sidebar);border-right:1px solid var(--border);overflow-y:auto;display:flex;flex-direction:column}
#tree{flex:1;padding:8px 0}
.tree-group{border-bottom:1px solid var(--border)}
.tree-row{display:flex;align-items:center;gap:6px;padding:7px 12px;cursor:pointer;user-select:none;font-size:13px}
.tree-row:hover{background:rgba(17,24,39,.03)}
.tree-row.selected{background:rgba(79,70,229,.06);border-left:3px solid var(--p)}
.tree-indent1{padding-left:28px}
.tree-indent2{padding-left:44px}
.badge{background:rgba(17,24,39,.05);color:var(--muted);font-size:11px;padding:1px 6px;border-radius:10px;margin-left:auto}
.chevron{font-size:10px;transition:transform .15s;flex-shrink:0}
.chevron.open{transform:rotate(90deg)}
#sidebar-footer{padding:10px 12px;border-top:1px solid var(--border)}
#new-group-btn{width:100%;padding:6px;font-size:12px;border:1px dashed var(--border);border-radius:var(--r);background:none;cursor:pointer;color:var(--muted)}
#new-group-btn:hover{border-color:var(--p);color:var(--p)}
/* Main */
#main{flex:1;overflow-y:auto;padding:20px 24px}
/* Views */
.view{display:none}.view.active{display:block}
.page-header{display:flex;align-items:center;gap:10px;margin-bottom:16px;flex-wrap:wrap}
.page-title{font-size:16px;font-weight:600}
.breadcrumb{font-size:12px;color:var(--muted)}
.btn{padding:6px 14px;border-radius:var(--r);font-size:12px;font-weight:600;cursor:pointer;border:none;transition:opacity .15s}
.btn:hover{opacity:.85}
.btn-primary{background:var(--p);color:#fff}
.btn-danger{background:var(--danger);color:#fff}
.btn-outline{background:none;border:1px solid var(--border);color:var(--text)}
/* Dropzone */
#dropzone{border:2px dashed var(--border);border-radius:var(--r);padding:28px;text-align:center;color:var(--muted);cursor:pointer;margin-bottom:16px;font-size:13px;transition:border-color .15s}
#dropzone:hover,#dropzone.over{border-color:var(--p);color:var(--p)}
/* Table */
.tbl{width:100%;border-collapse:collapse;font-size:13px}
.tbl th{text-align:left;padding:8px 10px;border-bottom:2px solid var(--border);color:var(--muted);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.4px}
.tbl td{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:middle}
.tbl tr:hover td{background:rgba(17,24,39,.02)}
.chip{display:inline-block;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:600}
.chip-green{background:#d1fae5;color:#065f46}
.chip-yellow{background:#fef3c7;color:#92400e}
.chip-blue{background:#e0e7ff;color:#3730a3}
/* Search results */
.result-card{border:1px solid var(--border);border-radius:var(--r);padding:12px 14px;margin-bottom:10px;background:var(--card)}
.result-score-bar{height:4px;border-radius:2px;background:var(--p);margin-bottom:8px}
.result-title{font-weight:600;font-size:13px;margin-bottom:4px}
.result-meta{font-size:11px;color:var(--muted);margin-bottom:6px}
.result-snippet{font-size:12px;color:var(--text);line-height:1.5;border-left:3px solid var(--border);padding-left:8px}
/* Admin modal */
#admin-modal{display:none;position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:200;align-items:flex-start;justify-content:center;padding-top:60px}
#admin-modal.open{display:flex}
#admin-box{background:#fff;border-radius:var(--r);width:760px;max-height:80vh;overflow-y:auto;padding:24px;box-shadow:0 8px 40px rgba(0,0,0,.15)}
#admin-box h2{font-size:16px;font-weight:700;margin-bottom:16px;color:var(--p)}
.tab-bar{display:flex;gap:0;border-bottom:2px solid var(--border);margin-bottom:16px}
.tab{padding:8px 16px;cursor:pointer;font-size:13px;font-weight:600;color:var(--muted);border-bottom:2px solid transparent;margin-bottom:-2px}
.tab.active{color:var(--p);border-bottom-color:var(--p)}
.form-row{display:flex;gap:10px;margin-bottom:10px;align-items:flex-end;flex-wrap:wrap}
.form-row input,.form-row select{padding:7px 10px;border:1px solid var(--border);border-radius:var(--r);font-size:13px;outline:none;flex:1;min-width:120px}
.form-row input:focus,.form-row select:focus{border-color:var(--p)}
.form-row label{font-size:11px;color:var(--muted);display:block;margin-bottom:3px}
/* Toast */
#toast-container{position:fixed;bottom:20px;right:20px;z-index:300;display:flex;flex-direction:column;gap:8px}
.toast{background:#fff;border-radius:var(--r);padding:10px 16px;box-shadow:0 4px 16px rgba(0,0,0,.12);font-size:13px;display:flex;align-items:center;gap:8px;animation:slideIn .2s ease;border-left:4px solid var(--p)}
.toast.error{border-left-color:var(--danger)}
.toast.success{border-left-color:var(--success)}
@keyframes slideIn{from{transform:translateX(60px);opacity:0}to{transform:translateX(0);opacity:1}}
/* Close btn */
.close-btn{background:none;border:none;cursor:pointer;font-size:18px;color:var(--muted);padding:0 4px;float:right}
.spinner{display:inline-block;width:10px;height:10px;border:2px solid currentColor;border-top-color:transparent;border-radius:50%;animation:spin .6s linear infinite;vertical-align:middle}
@keyframes spin{to{transform:rotate(360deg)}}
.bin-icon{background:none;border:none;font-size:15px;cursor:pointer;color:var(--danger);padding:2px 6px;border-radius:4px}
.bin-icon:hover{background:rgba(239,68,68,.08)}
.bin-icon.disabled{color:#d1d5db;cursor:not-allowed}
.doc-row-sel td{background:rgba(79,70,229,.04)!important}
.doc-row-sel td:first-child{border-left:3px solid var(--p)}
.drop-target{background:rgba(79,70,229,.08)!important;border-left:3px solid var(--p)!important}
.doc-row.dragging{opacity:.5}
</style></head><body>

<div id=topbar>
  <div id=logo>🗄️ RAG</div>
  <input id=search-input placeholder="Search documents…" onkeydown="if(event.key==='Enter')doSearch()">
  <div id=stats-bar style="font-size:11px;color:var(--muted);white-space:nowrap;display:flex;gap:10px"></div>
  <span id=user-badge></span>
  <button id=gear-btn title="Admin" onclick="openAdmin()">⚙️</button>
  <a id=logout-btn href=/logout>Logout</a>
</div>

<div id=body>
  <div id=sidebar>
    <div id=tree></div>
    <div id=sidebar-footer style="padding:12px;border-top:1px solid var(--border);display:flex;gap:8px">
      <button id=new-group-btn onclick="showNewGroupModal()" style="flex:1;padding:8px;background:var(--p);color:#fff;border:none;border-radius:4px;cursor:pointer;font-size:12px;font-weight:600">+ Group</button>
      <button id=new-project-btn onclick="showNewProjectModal()" style="flex:1;padding:8px;background:var(--p);color:#fff;border:none;border-radius:4px;cursor:pointer;font-size:12px;font-weight:600">+ Project</button>
    </div>
  </div>
  <div id=main>
    <div id=view-welcome class="view active">
      <div style="max-width:480px;margin:60px auto;text-align:center;color:var(--muted)">
        <div style="font-size:48px;margin-bottom:16px">📁</div>
        <div style="font-size:16px;font-weight:600;color:var(--text);margin-bottom:8px">Welcome to RAG Dashboard</div>
        <div style="font-size:13px">Select a project from the left tree to view documents, or use the search bar above.</div>
      </div>
    </div>
    <div id=view-project class=view>
      <div class=page-header>
        <div>
          <div id=proj-breadcrumb class=breadcrumb></div>
          <div id=proj-title class=page-title></div>
        </div>
        <button class="btn btn-primary" onclick="document.getElementById('file-input').click()">⬆ Upload</button>
        <input id=file-input type=file multiple style=display:none onchange="uploadFiles(this.files)">
      </div>
      <div id=dropzone ondragover="event.preventDefault();this.classList.add('over')" ondragleave="this.classList.remove('over')" ondrop="this.classList.remove('over');uploadFiles(event.dataTransfer.files)">
        Drop files here or click Upload above
      </div>
      <div id=upload-status style="margin-bottom:10px;font-size:12px;color:var(--muted)"></div>
      <table class=tbl>
        <thead><tr><th style="width:24px"></th><th>Filename</th><th>Size</th><th>Chunks</th><th>Status</th><th>Date</th><th>Actions</th></tr></thead>
        <tbody id=doc-tbody></tbody>
      </table>
      <div id=doc-detail style="display:none;margin-top:16px;border:1px solid var(--border);border-radius:var(--r);background:#fff">
        <div style="display:flex;align-items:center;padding:10px 14px;border-bottom:1px solid var(--border);background:var(--sidebar)">
          <span style="font-weight:600;font-size:13px">📄 Document Details</span>
          <button onclick="closeDetail()" style="margin-left:auto;background:none;border:none;cursor:pointer;font-size:16px;color:var(--muted)">✕</button>
        </div>
        <!-- ITEM 9: Split detail pane into two columns -->
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:0;border-bottom:1px solid var(--border)">
          <!-- LEFT COLUMN: Metadata + Content Preview -->
          <div style="border-right:1px solid var(--border);padding:12px 14px">
            <div id=doc-detail-meta style="display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px;font-size:12px;margin-bottom:12px"></div>
            <div style="font-size:11px;font-weight:600;color:var(--muted);margin-bottom:6px;text-transform:uppercase;letter-spacing:.4px">Content Preview</div>
            <div id=doc-detail-content style="max-height:280px;overflow-y:auto;padding:10px 12px;background:var(--sidebar);border:1px solid var(--border);border-radius:var(--r);font-family:Monaco,monospace;font-size:12px;line-height:1.6;white-space:pre-wrap;word-break:break-word">Loading…</div>
          </div>
          <!-- RIGHT COLUMN: RAG Search (ITEM 10) -->
          <div style="padding:12px 14px;display:flex;flex-direction:column">
            <div style="font-size:11px;font-weight:600;color:var(--muted);margin-bottom:8px;text-transform:uppercase;letter-spacing:.4px">RAG Search</div>
            <div style="display:flex;gap:8px;margin-bottom:10px">
              <input id=ragSearchInput type="text" placeholder="Search in document..." style="flex:1;padding:6px 8px;border:1px solid var(--border);border-radius:4px;font-size:12px">
              <button onclick="performRagSearch()" style="padding:6px 12px;background:var(--p);color:#fff;border:none;border-radius:4px;cursor:pointer;font-size:11px;font-weight:600">Search</button>
            </div>
            <div id=ragSearchResults style="flex:1;overflow-y:auto;border:1px solid var(--border);border-radius:4px;padding:8px;font-size:12px;background:var(--sidebar)">
              <div style="color:var(--muted)">No results yet</div>
            </div>
          </div>
        </div>
      </div>
    </div>
    <div id=view-search class=view>
      <div class=page-header>
        <div class=page-title>Search Results</div>
        <button class="btn btn-outline" onclick="closeSearch()">✕ Close</button>
      </div>
      <div style="display:flex;gap:10px;margin-bottom:16px;align-items:center;flex-wrap:wrap">
        <input id=search-query style="flex:1;min-width:200px;padding:7px 12px;border:1px solid var(--border);border-radius:var(--r);font-size:13px;outline:none" placeholder="Search documents…" onkeydown="if(event.key==='Enter')doSearch()">
        <select id=search-group style="padding:7px 10px;border:1px solid var(--border);border-radius:var(--r);font-size:13px"><option value="">All groups</option></select>
        <select id=search-project style="padding:7px 10px;border:1px solid var(--border);border-radius:var(--r);font-size:13px"><option value="">All projects</option></select>
        <label style="font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px">Top-K: 
          <input id=search-topk type=range min=1 max=20 value=5 style="width:80px" oninput="document.getElementById('topk-val').textContent=this.value">
          <span id=topk-val>5</span>
        </label>
        <button class="btn btn-primary" onclick="doSearch()">Search</button>
      </div>
      <div id=search-results></div>
    </div>
  </div>
</div>

<div id=admin-modal>
  <div id=admin-box>
    <button class=close-btn onclick="closeAdmin()">✕</button>
    <h2>⚙️ Admin Panel</h2>
    <div class=tab-bar>
      <div class=tab id=tab-users onclick="switchTab('users')" >Users</div>
      <div class=tab id=tab-groups onclick="switchTab('groups')">Groups</div>
    </div>
    <div id=admin-users-panel></div>
    <div id=admin-groups-panel style=display:none></div>
  </div>
</div>

<div id=toast-container></div>

<!-- ITEM 7: Move or Copy Modal -->
<div id="moveOrCopyModal" style="display:none;position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.5);z-index:1000;align-items:center;justify-content:center">
  <div style="background:#fff;border-radius:8px;padding:24px;width:420px;box-shadow:0 20px 25px rgba(0,0,0,0.15)">
    <h3 style="margin-bottom:16px" id="moveOrCopyTitle">Move or Copy Document?</h3>
    <div style="margin-bottom:20px;border:1px solid var(--border);border-radius:6px;padding:12px">
      <label style="display:block;margin-bottom:12px;cursor:pointer">
        <input type="radio" name="operation" value="move" checked id="opMove" style="margin-right:8px;cursor:pointer">
        <span id="moveLabel" style="cursor:pointer;font-weight:500">Move to Project</span>
      </label>
      <label style="display:block;cursor:pointer">
        <input type="radio" name="operation" value="copy" id="opCopy" style="margin-right:8px;cursor:pointer">
        <span id="copyLabel" style="cursor:pointer;font-weight:500">Copy to Project</span>
      </label>
    </div>
    <div style="display:flex;gap:8px;justify-content:flex-end">
      <button onclick="closeMoveOrCopyModal()" style="padding:8px 16px;background:var(--border);border:none;border-radius:4px;cursor:pointer">Cancel</button>
      <button onclick="confirmMoveOrCopy()" style="padding:8px 16px;background:var(--p);color:#fff;border:none;border-radius:4px;cursor:pointer">Confirm</button>
    </div>
  </div>
</div>

<!-- ITEM 5: New Group Modal -->
<div id="newGroupModal" style="display:none;position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.5);z-index:1000;align-items:center;justify-content:center">
  <div style="background:#fff;border-radius:8px;padding:24px;width:400px;box-shadow:0 20px 25px rgba(0,0,0,0.15)">
    <h3 style="margin-bottom:16px">Create New Group</h3>
    <input id="newGroupInput" type="text" placeholder="Group Name" style="width:100%;padding:8px;border:1px solid var(--border);border-radius:4px;margin-bottom:16px;font-size:13px">
    <div style="display:flex;gap:8px;justify-content:flex-end">
      <button onclick="closeNewGroupModal()" style="padding:8px 16px;background:var(--border);border:none;border-radius:4px;cursor:pointer">Cancel</button>
      <button onclick="createNewGroup()" style="padding:8px 16px;background:var(--success);color:#fff;border:none;border-radius:4px;cursor:pointer">Create</button>
    </div>
  </div>
</div>

<!-- ITEM 5: New Project Modal -->
<div id="newProjectModal" style="display:none;position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.5);z-index:1000;align-items:center;justify-content:center">
  <div style="background:#fff;border-radius:8px;padding:24px;width:400px;box-shadow:0 20px 25px rgba(0,0,0,0.15)">
    <h3 style="margin-bottom:16px">Create New Project</h3>
    <label style="display:block;margin-bottom:8px;font-size:12px;color:var(--muted)">Group</label>
    <select id="newProjectGroupSelect" style="width:100%;padding:8px;border:1px solid var(--border);border-radius:4px;margin-bottom:16px;font-size:13px">
      <option value="">Select a group...</option>
    </select>
    <label style="display:block;margin-bottom:8px;font-size:12px;color:var(--muted)">Project Name</label>
    <input id="newProjectInput" type="text" placeholder="Project Name" style="width:100%;padding:8px;border:1px solid var(--border);border-radius:4px;margin-bottom:12px;font-size:13px">
    <label style="display:block;margin-bottom:8px;font-size:12px;color:var(--muted)">Description (optional)</label>
    <textarea id="newProjectDesc" placeholder="Brief description of this project..." style="width:100%;padding:8px;border:1px solid var(--border);border-radius:4px;margin-bottom:16px;font-size:13px;resize:vertical;min-height:60px"></textarea>
    <div style="display:flex;gap:8px;justify-content:flex-end">
      <button onclick="closeNewProjectModal()" style="padding:8px 16px;background:var(--border);border:none;border-radius:4px;cursor:pointer">Cancel</button>
      <button onclick="createNewProject()" style="padding:8px 16px;background:var(--success);color:#fff;border:none;border-radius:4px;cursor:pointer">Create</button>
    </div>
  </div>
</div>

<!-- Edit Project Modal -->
<div id="editProjectModal" style="display:none;position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.5);z-index:1000;align-items:center;justify-content:center">
  <div style="background:#fff;border-radius:8px;padding:24px;width:400px;box-shadow:0 20px 25px rgba(0,0,0,0.15)">
    <h3 style="margin-bottom:16px">Edit Project</h3>
    <input type="hidden" id="editProjectId">
    <label style="display:block;margin-bottom:8px;font-size:12px;color:var(--muted)">Project Name</label>
    <input id="editProjectName" type="text" style="width:100%;padding:8px;border:1px solid var(--border);border-radius:4px;margin-bottom:12px;font-size:13px">
    <label style="display:block;margin-bottom:8px;font-size:12px;color:var(--muted)">Description</label>
    <textarea id="editProjectDesc" style="width:100%;padding:8px;border:1px solid var(--border);border-radius:4px;margin-bottom:16px;font-size:13px;resize:vertical;min-height:60px"></textarea>
    <div style="display:flex;gap:8px;justify-content:flex-end">
      <button onclick="closeEditProjectModal()" style="padding:8px 16px;background:var(--border);border:none;border-radius:4px;cursor:pointer">Cancel</button>
      <button onclick="saveEditProject()" style="padding:8px 16px;background:var(--p);color:#fff;border:none;border-radius:4px;cursor:pointer">Save</button>
    </div>
  </div>
</div>

<script>
const S = { groups: [], projectId: null, groupName: null, projectName: null, user: null, isAdmin: false };

async function api(url, opts={}) {
  const r = await fetch(url, {headers:{'Content-Type':'application/json'}, ...opts});
  if (!r.ok) { const e = await r.text(); throw new Error(e); }
  return r.json();
}

function showToast(msg, type='success') {
  const t = document.createElement('div');
  t.className = 'toast ' + type;
  t.textContent = msg;
  document.getElementById('toast-container').appendChild(t);
  setTimeout(() => t.remove(), 4000);
}

function confirmDelete(btn, msg, onConfirm) {
  const orig = btn.outerHTML;
  btn.outerHTML = '<span class="del-confirm">' + msg +
    ' <button onclick="this.parentNode.outerHTML=decodeURIComponent(this.parentNode.dataset.orig)" style="cursor:pointer">✗</button>' +
    ' <button style="color:var(--danger);font-weight:700;cursor:pointer" onclick="window.__delcb && window.__delcb()">✓</button>' +
    '</span>';
  const span = document.querySelector('.del-confirm');
  if(span) span.dataset.orig = encodeURIComponent(orig);
  window.__delcb = () => { onConfirm(); window.__delcb = null; };
}

function showView(v) {
  document.querySelectorAll('.view').forEach(x=>x.classList.remove('active'));
  document.getElementById('view-'+v).classList.add('active');
}

// ── ITEM 5: New Group/Project Modal Functions ──────────────────────────────
function showNewGroupModal() {
  document.getElementById('newGroupInput').value = '';
  document.getElementById('newGroupModal').style.display = 'flex';
  document.getElementById('newGroupInput').focus();
}

function closeNewGroupModal() {
  document.getElementById('newGroupModal').style.display = 'none';
}

async function createNewGroup() {
  const name = document.getElementById('newGroupInput').value.trim();
  if (!name) { showToast('Group name required', 'error'); return; }
  try {
    const result = await api('/api/groups', { method: 'POST', body: JSON.stringify({ name }) });
    showToast(`Group "${name}" created`, 'success');
    closeNewGroupModal();
    fetchTree();
  } catch (e) {
    showToast('Create group failed: ' + e.message, 'error');
  }
}

function showNewProjectModal() {
  document.getElementById('newProjectInput').value = '';
  document.getElementById('newProjectGroupSelect').value = '';
  // Populate group dropdown from tree data (S.groups is set by fetchTree)
  const groups = (S.groups || []).filter(g => g.id);
  const select = document.getElementById('newProjectGroupSelect');
  if (groups.length === 0) {
    // Tree not yet loaded — fetch and retry
    api('/api/tree').then(tree => {
      S.groups = tree;
      select.innerHTML = '<option value="">Select a group...</option>' +
        tree.map(g => `<option value="${g.id}">${esc(g.name)}</option>`).join('');
    });
  } else {
    select.innerHTML = '<option value="">Select a group...</option>' +
      groups.map(g => `<option value="${g.id}">${esc(g.name)}</option>`).join('');
  }
  document.getElementById('newProjectModal').style.display = 'flex';
  document.getElementById('newProjectInput').focus();
}

function closeNewProjectModal() {
  document.getElementById('newProjectModal').style.display = 'none';
}

async function createNewProject() {
  const groupId = parseInt(document.getElementById('newProjectGroupSelect').value);
  const name = document.getElementById('newProjectInput').value.trim();
  const description = document.getElementById('newProjectDesc').value.trim();
  if (!groupId || !name) { showToast('Select group and enter project name', 'error'); return; }
  try {
    const result = await api('/api/projects', { method: 'POST', body: JSON.stringify({ group_id: groupId, name, description }) });
    showToast(`Project "${name}" created`, 'success');
    closeNewProjectModal();
    fetchTree();
  } catch (e) {
    showToast('Create project failed: ' + e.message, 'error');
  }
}

// ── ITEM 10: RAG Search Function ──────────────────────────────────────────
async function performRagSearch() {
  const query = document.getElementById('ragSearchInput').value.trim();
  if (!query) {
    showToast('Enter a search query', 'error');
    return;
  }
  
  const resultsDiv = document.getElementById('ragSearchResults');
  resultsDiv.innerHTML = '<div style="color:var(--muted)">Searching...</div>';
  
  try {
    // POST to dashboard backend proxy (avoids CORS)
    const response = await fetch('/api/search', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: query, top_k: 5 })
    });
    
    if (!response.ok) {
      throw new Error(`Search error: ${response.status} ${response.statusText}`);
    }
    
    const results = await response.json();
    const docs = results.results || [];
    
    if (docs.length === 0) {
      resultsDiv.innerHTML = '<div style="color:var(--muted)">No results found</div>';
      return;
    }
    
    // Render results with score visualization
    resultsDiv.innerHTML = docs.map(doc => {
      const score = Math.max(0, Math.min(1, parseFloat(doc.score || 0)));
      const scorePercent = (score * 100).toFixed(0);
      const snippet = (doc.content || '').substring(0, 120).replace(/\\n/g, ' ');
      const docName = doc.filename || doc.meta?.filename || 'Unknown';
      const projectId = doc.project_id;
      const scoreColor = score > 0.7 ? 'var(--success)' : (score > 0.4 ? '#f59e0b' : '#ef4444');
      
      return `
        <div style="margin-bottom:10px;padding:10px;border:1px solid var(--border);border-radius:4px;background:var(--card)">
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
            <div style="flex:1;font-weight:600;font-size:11px;color:var(--text)">📄 ${esc(docName)}</div>
            <div style="font-size:10px;color:#fff;background:${scoreColor};padding:2px 6px;border-radius:3px">${scorePercent}%</div>
          </div>
          ${projectId ? `<div style="font-size:10px;color:var(--muted);margin-bottom:4px">Project ID: ${projectId}</div>` : ''}
          <div style="color:var(--muted);font-size:11px;line-height:1.4">${esc(snippet)}…</div>
        </div>
      `;
    }).join('');
    
  } catch (e) {
    resultsDiv.innerHTML = `<div style="color:var(--danger);font-size:11px">Error: ${esc(e.message)}</div>`;
    console.error('RAG search error:', e);
  }
}

// ── ITEM 7: Move or Copy Modal Functions ───────────────────────────────────
let pendingMoveOrCopy = null;

function showMoveOrCopyModal(docId, docName, projectId, projectName) {
  document.getElementById('moveOrCopyTitle').textContent = `Move or Copy "${docName}"?`;
  document.getElementById('moveLabel').textContent = `Move to "${projectName}"`;
  document.getElementById('copyLabel').textContent = `Copy to "${projectName}"`;
  document.getElementById('opMove').checked = true;
  
  pendingMoveOrCopy = { docId, docName, projectId, projectName };
  document.getElementById('moveOrCopyModal').style.display = 'flex';
}

function closeMoveOrCopyModal() {
  document.getElementById('moveOrCopyModal').style.display = 'none';
  pendingMoveOrCopy = null;
}

async function confirmMoveOrCopy() {
  if (!pendingMoveOrCopy) return;
  const { docId, docName, projectId, projectName } = pendingMoveOrCopy;
  const operation = document.querySelector('input[name="operation"]:checked').value;
  
  closeMoveOrCopyModal();
  
  try {
    if (operation === 'move') {
      await api(`/api/documents/${docId}/move`, { method: 'PATCH', body: JSON.stringify({ project_id: projectId }) });
      showToast(`Moved "${docName}" to "${projectName}"`, 'success');
    } else {
      // ITEM 8: Call copy endpoint (needs to be implemented in backend)
      await api(`/api/documents/${docId}/copy`, { method: 'POST', body: JSON.stringify({ project_id: projectId }) });
      showToast(`Copied "${docName}" to "${projectName}"`, 'success');
    }
    fetchDocuments(S.projectId);
    fetchTree();
  } catch (e) {
    showToast(`Operation failed: ${e.message}`, 'error');
  }
}

// ── Tree ──────────────────────────────────────────────────────────────────
async function fetchTree() {
  const tree = await api('/api/tree');
  S.groups = tree;
  renderTree(tree);
}

function renderTree(groups) {
  const el = document.getElementById('tree');
  el.innerHTML = '';
  groups.forEach(g => {
    const gDiv = document.createElement('div');
    gDiv.className = 'tree-group';
    gDiv.innerHTML = `<div class="tree-row" onclick="toggleGroup(this, ${g.id})">\n      <span class=chevron>▶</span>\n      <span>📁 ${esc(g.name)}</span>\n      <span class=badge>${countDocs(g)} docs</span>\n    </div><div class="group-children" data-gid="${g.id}" style=display:none></div>`;
    el.appendChild(gDiv);
    const ch = gDiv.querySelector('.group-children');
    g.projects.forEach(p => {
      const descSnippet = p.description ? `<div style="font-size:11px;color:var(--muted);padding:2px 12px 4px 44px;line-height:1.3">${esc(p.description.slice(0,100))}${p.description.length>100?'…':''}</div>` : '';
      const editBtn = `<button onclick="event.stopPropagation();showEditProjectModal(${p.id},'${esc(p.name)}','${esc(p.description||'')}')" title="Edit" style="background:none;border:none;cursor:pointer;font-size:12px;padding:1px 4px;color:var(--muted);flex-shrink:0">✏️</button>`;
      ch.innerHTML += `<div class="tree-row tree-indent1 proj-row" data-pid="${p.id}" data-gname="${esc(g.name)}" data-pname="${esc(p.name)}" onclick="selectProject(${p.id},'${esc(g.name)}','${esc(p.name)}',this)" ondragover="event.preventDefault();this.classList.add('drop-target')" ondragleave="this.classList.remove('drop-target')" ondrop="onDocDrop(event,${p.id},'${esc(p.name)}')">\n        <span class=chevron>▶</span>\n        <span style="flex:1">📂 ${esc(p.name)}</span>\n        ${editBtn}\n        <span class=badge>${(p.documents||[]).length}</span>\n      </div>${descSnippet}<div class="proj-docs" data-pid-docs="${p.id}" style=display:none></div>`;
    });
  });
}

function countDocs(g) {
  return (g.projects||[]).reduce((s,p)=>s+(p.documents||[]).length,0);
}

function toggleGroup(row, gid) {
  const ch = row.nextElementSibling;
  const cv = row.querySelector('.chevron');
  const open = ch.style.display !== 'none';
  ch.style.display = open ? 'none' : 'block';
  cv.classList.toggle('open', !open);
}

function selectProject(pid, gname, pname, row) {
  const docsEl = document.querySelector(`.proj-docs[data-pid-docs="${pid}"]`);
  const cv = row.querySelector('.chevron');
  const open = docsEl.style.display !== 'none';
  docsEl.style.display = open ? 'none' : 'block';
  cv.classList.toggle('open', !open);

  document.querySelectorAll('.proj-row').forEach(r=>r.classList.remove('selected'));
  row.classList.add('selected');

  S.projectId = pid; S.groupName = gname; S.projectName = pname;
  loadProject(pid, gname, pname);
  // ITEM 4: Remove documents from left pane tree
  // renderInlineDocs(pid, docsEl);
}

function renderInlineDocs(pid, container) {
  const g = S.groups.find(g=>g.projects.some(p=>p.id===pid));
  if(!g) return;
  const p = g.projects.find(p=>p.id===pid);
  if(!p) return;
  container.innerHTML = (p.documents||[]).map(d=>`\n    <div class="tree-row tree-indent2" style="font-size:12px">\n      <span>📄 ${esc(d.filename)}</span>\n      <span class=badge>${d.chunk_count||0}</span>\n      ${S.isAdmin ? `<button onclick="deleteDoc('${d.doc_id}',this)" style="margin-left:auto;background:none;border:none;color:var(--danger);cursor:pointer;font-size:11px">✕</button>` : ''}\n    </div>`).join('');
}

// ── Project view ──────────────────────────────────────────────────────────
function loadProject(pid, gname, pname) {
  S.projectId = pid;
  document.getElementById('proj-breadcrumb').textContent = gname;
  document.getElementById('proj-title').textContent = pname;
  showView('project');
  fetchDocuments(pid);
}

async function fetchDocuments(pid) {
  const data = await api('/api/documents?project_id='+pid);
  const tbody = document.getElementById('doc-tbody');
  tbody.innerHTML = (data.documents||[]).map(d=>{
    const binBtn = S.isAdmin
      ? `<button class="bin-icon" title="Delete" onclick="event.stopPropagation();deleteDoc('${d.doc_id}',this)">🗑</button>`
      : `<button class="bin-icon disabled" title="Admin only" disabled>🗑</button>`;
    const statusChip = d.indexed
      ? '<span class="chip chip-green">✓ Indexed</span>'
      : `<span class="chip chip-yellow" id="status-${d.doc_id}"><span class="spinner"></span> Indexing…</span>`;
    const sizeStr = d.file_size ? Math.round(d.file_size/1024)+' KB' : 'N/A';
    return `<tr class="doc-row" draggable="true" ondragstart="onDocDragStart(event,'${d.doc_id}','${esc(d.filename)}')" ondragend="onDocDragEnd(event)" onclick="showDetail('${d.doc_id}',this)">
      <td style="cursor:grab;color:var(--muted);padding:4px 8px">⠿</td>
      <td style="font-weight:500">${esc(d.filename)}</td>
      <td>${sizeStr}</td>
      <td>${d.chunk_count||0}</td>
      <td>${statusChip}</td>
      <td style="color:var(--muted);font-size:12px">${d.created_at?d.created_at.slice(0,16).replace('T',' '):'-'}</td>
      <td>${binBtn}</td>
    </tr>`;
  }).join('');
  
  (data.documents||[]).forEach(d => {
    if (!d.indexed) pollIndexing(d.doc_id);
  });
}

async function deleteDoc(docId, btn) {
  const row = btn.closest('tr');
  const filename = row ? row.cells[1].textContent : docId;
  const orig = btn.outerHTML;
  btn.outerHTML = `<span class="del-confirm" onclick="event.stopPropagation()">Delete ${esc(filename)}? <button style="cursor:pointer" onclick="this.parentNode.outerHTML=''">✗</button> <button style="color:var(--danger);font-weight:700;cursor:pointer" onclick="confirmDeleteDoc('${docId}',this)">✓</button></span>`;
}
async function confirmDeleteDoc(docId, btn) {
  try {
    await api('/api/documents/'+docId, {method:'DELETE'});
    showToast('Document deleted','success');
    fetchDocuments(S.projectId); fetchTree(); fetchStats();
  } catch(e) { showToast('Delete failed: '+e.message,'error'); }
}

// ── Upload ────────────────────────────────────────────────────────────────
async function uploadFiles(files) {
  if(!S.projectId) { showToast('Select a project first','error'); return; }
  const status = document.getElementById('upload-status');
  for(const f of files) {
    status.innerHTML = `⏳ <b>${esc(f.name)}</b>: Storing… → Chunking… → Embedding…`;
    const fd = new FormData();
    fd.append('file', f);
    fd.append('project_id', S.projectId);
    try {
      const r = await fetch('/api/upload', {method:'POST', body:fd});
      if(!r.ok) throw new Error(await r.text());
      const d = await r.json();
      if (d.indexed) {
        status.innerHTML = `✅ <b>${esc(f.name)}</b>: Done (${d.chunk_count} chunks)`;
      } else {
        status.innerHTML = `✅ <b>${esc(f.name)}</b>: Stored — indexing in background…`;
      }
      showToast('✓ '+f.name+' uploaded');
      fetchDocuments(S.projectId);
      fetchTree();
      fetchStats();
    } catch(e) {
      status.innerHTML = `✗ <b>${esc(f.name)}</b>: `+e.message;
      showToast('Upload failed: '+e.message, 'error');
    }
  }
}

// ── Search ────────────────────────────────────────────────────────────────
// BUG FIX #2: Navigate to document from search results
async function navigateToDoc(docId, projectId) {
  if (!docId) return;
  
  // Find project info in tree for selectProject call
  let projectName = 'Unknown';
  let groupName = 'Unknown';
  for (const group of S.groups) {
    const project = (group.projects || []).find(p => p.id === projectId);
    if (project) {
      projectName = project.name;
      groupName = group.name;
      break;
    }
  }
  
  // Navigate to project if different from current
  if (projectId !== S.projectId) {
    // Find and click the project row to expand tree
    const projRow = document.querySelector(`.proj-row[data-pid="${projectId}"]`);
    if (projRow) {
      selectProject(projectId, groupName, projectName, projRow);
    }
  }
  
  // Show document detail panel
  const docRow = document.querySelector(`tr[onclick*="showDetail('${docId}"]`);
  if (docRow) {
    showDetail(docId, docRow);
  } else {
    // If row not in DOM yet, fetch documents first then show detail
    await fetchDocuments(projectId);
    showDetail(docId, null);
  }
  
  // Show project view (close search)
  showView('project');
}

async function doSearch() {
  const topInput = document.getElementById('search-input');
  const qInput = document.getElementById('search-query');
  if(document.activeElement === topInput) {
    qInput.value = topInput.value;
  }
  
  const q = qInput.value.trim();
  if(!q) return;
  const top_k = parseInt(document.getElementById('search-topk').value) || 5;
  const group_id = document.getElementById('search-group').value;
  const project_id = document.getElementById('search-project').value;

  showView('search');
  document.getElementById('search-results').innerHTML = '<div style="color:var(--muted)">Searching…</div>';
  try {
    const d = await api('/api/search', {method:'POST', body:JSON.stringify({query:q, top_k:top_k})});
    const results = d.results||[];
    if(!results.length) {
      document.getElementById('search-results').innerHTML = '<div style="color:var(--muted);padding:20px">No results found.</div>';
      return;
    }
    document.getElementById('search-results').innerHTML = results.map(r=>`
      <div class=result-card onclick="navigateToDoc('${r.doc_uuid||''}', ${r.project_id||'null'})" style="cursor:pointer">
        <div class=result-score-bar style="width:${Math.round((r.score||0)*100)}%"></div>
        <div class=result-title>${esc(r.filename||'Unknown')}</div>
        <div class=result-meta>Score: ${((r.score||0)*100).toFixed(0)}% · Project ID: ${r.project_id||'-'}</div>
        <div class=result-snippet>${esc((r.content||'').slice(0,300))}</div>
      </div>`).join('');
  } catch(e) {
    document.getElementById('search-results').innerHTML = '<div style="color:var(--danger)">Search error: '+esc(e.message)+'</div>';
  }
}

function closeSearch() {
  document.getElementById('search-input').value = '';
  document.getElementById('search-query').value = '';
  if(S.projectId) showView('project');
  else showView('welcome');
}

// ── Admin ─────────────────────────────────────────────────────────────────
let adminTab = 'users';
function openAdmin() { document.getElementById('admin-modal').classList.add('open'); switchTab('users'); }
function closeAdmin() { document.getElementById('admin-modal').classList.remove('open'); }
document.getElementById('admin-modal').addEventListener('click', e=>{ if(e.target===document.getElementById('admin-modal')) closeAdmin(); });

function switchTab(t) {
  adminTab = t;
  document.getElementById('tab-users').classList.toggle('active', t==='users');
  document.getElementById('tab-groups').classList.toggle('active', t==='groups');
  document.getElementById('admin-users-panel').style.display = t==='users'?'block':'none';
  document.getElementById('admin-groups-panel').style.display = t==='groups'?'block':'none';
  if(t==='users') loadAdminUsers(); else loadAdminGroups();
}

async function loadAdminUsers() {
  const panel = document.getElementById('admin-users-panel');
  const d = await api('/api/admin/users');
  const groupsData = await api('/api/groups');
  const allGroups = groupsData.groups||[];
  panel.innerHTML = `
    <div class=form-row style="margin-bottom:16px">
      <div><label>Username</label><input id=nu-user placeholder=username></div>
      <div><label>Password</label><input id=nu-pass type=password placeholder=password></div>
      <div><label>Admin</label><select id=nu-admin><option value=false>User</option><option value=true>Admin</option></select></div>
      <button class="btn btn-primary" onclick="createUser()">Add User</button>
    </div>
    <table class=tbl>
      <thead><tr><th>ID</th><th>Username</th><th>Role</th><th>API Key</th><th>Groups</th><th>Actions</th></tr></thead>
      <tbody>${(d.users||[]).map(u=>{
        const maskedKey = maskApiKey(u.api_key);
        return `<tr>
        <td style="color:var(--muted)">${u.id}</td>
        <td style="font-weight:500">${esc(u.username)}</td>
        <td><span class="chip ${u.is_admin?'chip-blue':'chip-green'}">${u.is_admin?'Admin':'User'}</span></td>
        <td>
          <div style="display:flex;gap:6px;align-items:center">
            <code id="key-${u.id}" style="font-family:Monaco,monospace;font-size:11px;background:var(--sidebar);padding:2px 6px;border-radius:3px;user-select:all" data-full="${esc(u.api_key)}" data-masked="${maskedKey}">${maskedKey}</code>
            <button style="background:none;border:none;cursor:pointer;font-size:12px;padding:2px 4px" title="Reveal/Hide" onclick="toggleRevealKey(${u.id})">👁</button>
            <button style="background:none;border:none;cursor:pointer;font-size:12px;padding:2px 4px" title="Copy to clipboard" onclick="copyApiKey(${u.id})">📋</button>
            <button style="background:none;border:none;cursor:pointer;font-size:12px;padding:2px 4px" title="Regenerate" onclick="regenerateApiKey(${u.id},'${esc(u.username)}')" >🔄</button>
          </div>
        </td>
        <td><span style="font-size:12px">${(u.groups||[]).map(g=>esc(g.name)).join(', ')||'-'}</span></td>
        <td style="display:flex;gap:6px;flex-wrap:wrap">
          <select id="grp-sel-${u.id}" style="font-size:12px;padding:3px 6px;border:1px solid var(--border);border-radius:4px">
            ${allGroups.map(g=>`<option value=${g.id}>${esc(g.name)}</option>`).join('')}
          </select>
          <button class="btn btn-outline" style="padding:3px 8px;font-size:11px" onclick="addUserToGroup(${u.id})">+ Group</button>
          <button class="btn btn-danger" style="padding:3px 8px;font-size:11px" onclick="deleteUser(${u.id},this)">Del</button>
        </td>
      </tr>`;
      }).join('')}</tbody>
    </table>`;
}

function maskApiKey(key) {
  if (!key) return '(no key)';
  if (key.length < 6) return '•'.repeat(key.length);
  return '•'.repeat(key.length - 6) + key.slice(-6);
}

function toggleRevealKey(uid) {
  const el = document.getElementById('key-' + uid);
  if (!el) return;
  const isRevealed = el.textContent === el.dataset.full;
  el.textContent = isRevealed ? el.dataset.masked : el.dataset.full;
}

async function copyApiKey(uid) {
  const el = document.getElementById('key-' + uid);
  if (!el) return;
  const fullKey = el.dataset.full;
  try {
    await navigator.clipboard.writeText(fullKey);
    showToast('API key copied to clipboard', 'success');
  } catch (e) {
    showToast('Failed to copy: ' + e.message, 'error');
  }
}

async function regenerateApiKey(uid, username) {
  if (!confirm(`Regenerate API key for "${username}"? This will invalidate the current key.`)) return;
  
  try {
    const result = await api(`/api/admin/users/${uid}/regenerate-api-key`, { method: 'POST' });
    const newKey = result.api_key;
    
    // Update the display
    const el = document.getElementById('key-' + uid);
    if (el) {
      const masked = maskApiKey(newKey);
      el.dataset.full = newKey;
      el.dataset.masked = masked;
      el.textContent = masked;
    }
    
    showToast('API key regenerated!', 'success');
  } catch (e) {
    showToast('Regenerate failed: ' + e.message, 'error');
  }
}

async function createUser() {
  const username=document.getElementById('nu-user').value.trim();
  const password=document.getElementById('nu-pass').value;
  const is_admin=document.getElementById('nu-admin').value==='true';
  if(!username||!password){showToast('Fill all fields','error');return;}
  await api('/api/admin/users',{method:'POST',body:JSON.stringify({username,password,is_admin,group_ids:[]})});
  showToast('User created'); loadAdminUsers();
}

async function addUserToGroup(uid) {
  const gid = parseInt(document.getElementById('grp-sel-'+uid).value);
  await api('/api/admin/users/'+uid+'/groups',{method:'POST',body:JSON.stringify({add:[gid],remove:[]})});
  showToast('Group assigned'); loadAdminUsers();
}

async function deleteUser(uid, btn) {
  confirmDelete(btn, 'Delete?', async()=>{ await api('/api/admin/users/'+uid,{method:'DELETE'}); showToast('User deleted'); loadAdminUsers(); });
}

async function loadAdminGroups() {
  const panel = document.getElementById('admin-groups-panel');
  const d = await api('/api/groups');
  panel.innerHTML = `
    <div class=form-row style="margin-bottom:16px">
      <div><label>Group name</label><input id=ng-name placeholder="Group name"></div>
      <button class="btn btn-primary" onclick="createGroup()">Add Group</button>
    </div>
    <table class=tbl>
      <thead><tr><th>ID</th><th>Name</th><th>Projects</th><th>Actions</th></tr></thead>
      <tbody>${(d.groups||[]).map(g=>`<tr>\n        <td style="color:var(--muted)">${g.id}</td>\n        <td style="font-weight:500">${esc(g.name)}</td>\n        <td style="font-size:12px">${g.project_count||0}</td>\n        <td><button class="btn btn-danger" style="padding:3px 8px;font-size:11px" onclick="deleteGroup(${g.id},this)">Del</button></td>\n      </tr>`).join('')}</tbody>
    </table>`;
}

async function createGroup() {
  const name=document.getElementById('ng-name').value.trim();
  if(!name){showToast('Enter group name','error');return;}
  await api('/api/groups',{method:'POST',body:JSON.stringify({name})});
  showToast('Group created'); loadAdminGroups(); fetchTree();
}

async function deleteGroup(gid, btn) {
  confirmDelete(btn, 'Delete?', async()=>{ await api('/api/groups/'+gid,{method:'DELETE'}); showToast('Group deleted'); loadAdminGroups(); fetchTree(); });
}

// ── New group from sidebar ────────────────────────────────────────────────
async function showNewGroup() {
  const name = prompt('Group name:');
  if(!name) return;
  await api('/api/groups',{method:'POST',body:JSON.stringify({name})});
  showToast('Group created'); fetchTree();
}

// ── V4 Features ───────────────────────────────────────────────────────────
async function fetchStats() {
  try {
    const d = await api('/api/stats');
    document.getElementById('stats-bar').innerHTML =
      `📄 ${d.total_documents} docs &nbsp;|&nbsp; 🧩 ${d.total_chunks} chunks &nbsp;|&nbsp; 📁 ${d.total_groups} groups &nbsp;|&nbsp; 💾 ${d.disk_usage_mb} MB`;
  } catch(e) {}
}

async function pollIndexing(docId) {
  const iv = setInterval(async () => {
    try {
      const d = await api('/api/documents/'+docId);
      if(d.indexed) {
        clearInterval(iv);
        const chip = document.getElementById('status-'+docId);
        if(chip) chip.outerHTML = '<span class="chip chip-green">✓ Indexed</span>';
        fetchStats();
      }
    } catch(e) { clearInterval(iv); }
  }, 3000);
}

let selectedDocId = null;
function closeDetail() {
  document.getElementById('doc-detail').style.display='none';
  selectedDocId=null;
  document.querySelectorAll('.doc-row-sel').forEach(r=>r.classList.remove('doc-row-sel'));
}
async function showDetail(docId, rowEl) {
  if(selectedDocId===docId){closeDetail();return;}
  selectedDocId=docId;
  document.querySelectorAll('.doc-row-sel').forEach(r=>r.classList.remove('doc-row-sel'));
  if(rowEl) rowEl.classList.add('doc-row-sel');
  const pane=document.getElementById('doc-detail');
  const meta=document.getElementById('doc-detail-meta');
  const content=document.getElementById('doc-detail-content');
  pane.style.display='block';
  meta.innerHTML='<div style="color:var(--muted)">Loading…</div>';
  content.textContent='Loading…';
  try {
    const [d,c] = await Promise.all([api('/api/documents/'+docId), api('/api/documents/'+docId+'/content')]);
    meta.innerHTML=[
      ['Filename',esc(d.filename)],['Size',d.file_size?Math.round(d.file_size/1024)+' KB':'N/A'],
      ['Type',esc(d.mime_type||'unknown')],['Indexed',d.indexed?'✅ Yes':'⏳ No'],
      ['Chunks',d.chunk_count||0],['Uploaded by',esc(d.uploaded_by_username||'?')],
      ['Date',d.created_at?d.created_at.slice(0,16).replace('T',' '):'-'],
      ['Haystack ID',esc(d.haystack_index_id||'-')]
    ].map(([k,v])=>`<div><b style="color:var(--muted)">${k}:</b> ${v}</div>`).join('');
    content.textContent=c.content||'(no content)';
    // ITEM 10: Clear RAG search results and set up Enter key listener
    document.getElementById('ragSearchResults').innerHTML = '<div style="color:var(--muted)">No results yet</div>';
    document.getElementById('ragSearchInput').value = '';
    document.getElementById('ragSearchInput').onkeypress = (e) => {
      if (e.key === 'Enter') performRagSearch();
    };
  } catch(e){
    meta.innerHTML=`<div style="color:var(--danger)">${esc(e.message)}</div>`;
    content.textContent='';
  }
}

let dragDocId=null,dragDocName=null;
function onDocDragStart(e,docId,filename){dragDocId=docId;dragDocName=filename;e.currentTarget.classList.add('dragging');e.dataTransfer.effectAllowed='move';}
function onDocDragEnd(e){e.currentTarget.classList.remove('dragging');}
async function onDocDrop(e,projectId,projectName){
  e.preventDefault();
  document.querySelectorAll('.drop-target').forEach(el=>el.classList.remove('drop-target'));
  if(!dragDocId||projectId===S.projectId) return;
  const docId=dragDocId,docName=dragDocName; dragDocId=null; dragDocName=null;
  // ITEM 7: Show move/copy modal instead of direct move
  showMoveOrCopyModal(docId, docName, projectId, projectName);
}

// ── Init ──────────────────────────────────────────────────────────────────
function esc(s){ const d=document.createElement('div'); d.textContent=String(s||''); return d.innerHTML; }

// ── Edit Project Modal ────────────────────────────────────────────────────
function showEditProjectModal(pid, name, desc) {
  document.getElementById('editProjectId').value = pid;
  document.getElementById('editProjectName').value = name;
  document.getElementById('editProjectDesc').value = desc;
  document.getElementById('editProjectModal').style.display = 'flex';
}
function closeEditProjectModal() {
  document.getElementById('editProjectModal').style.display = 'none';
}
async function saveEditProject() {
  const pid = document.getElementById('editProjectId').value;
  const name = document.getElementById('editProjectName').value.trim();
  const description = document.getElementById('editProjectDesc').value.trim();
  if (!name) { showToast('Name required', 'error'); return; }
  try {
    await api('/api/projects/' + pid, { method: 'PUT', body: JSON.stringify({ name, description }) });
    showToast('Project updated', 'success');
    closeEditProjectModal();
    fetchTree();
  } catch (e) {
    showToast('Update failed: ' + e.message, 'error');
  }
}

async function init() {
  const me = await api('/api/me');
  S.user = me; S.isAdmin = me.is_admin;
  document.getElementById('user-badge').textContent = me.username + (me.is_admin?' 👑':'');
  if(me.is_admin) {
    document.getElementById('gear-btn').style.display='inline-block';
    document.getElementById('new-group-btn').style.display='block';
  }
  fetchTree();
  fetchStats();
  setInterval(fetchStats, 30000);
}
init();
</script></body></html>"""

# ── Routes ─────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    user = get_user(request)
    if not user:
        return RedirectResponse("/login", 302)
    resp = HTMLResponse(DASH_HTML.replace("__GEAR__", "inline-block" if user["is_admin"] else "none"),
                        headers={"Cache-Control": "no-store"})
    return resp

@app.get("/login", response_class=HTMLResponse)
def login_page():
    return HTMLResponse(LOGIN_HTML)

@app.post("/login")
def login(username: str = Form(...), password: str = Form(...)):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT id, password_hash, is_admin FROM ringorag.rag_users WHERE username=%s", (username,))
    row = cur.fetchone(); conn.close()
    if not row:
        return HTMLResponse(LOGIN_HTML + "<script>alert('Invalid credentials')</script>", 401)
    if not bcrypt.checkpw(password.encode(), row["password_hash"].encode()):
        return HTMLResponse(LOGIN_HTML + "<script>alert('Invalid credentials')</script>", 401)
    resp = HTMLResponse("<script>location='/'</script>")
    set_session(resp, row["id"])
    return resp

@app.get("/logout")
def logout():
    resp = RedirectResponse("/login", 302)
    resp.delete_cookie("session")
    return resp

@app.get("/api/me")
def api_me(request: Request):
    user = get_user(request)
    if not user: return JSONResponse({"error": "not authenticated"}, 401)
    return JSONResponse(serial(user))

@app.get("/api/tree")
def api_tree(request: Request):
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    conn = get_conn(); cur = conn.cursor()
    if user["is_admin"]:
        cur.execute("SELECT id, name FROM ringorag.rag_groups ORDER BY name")
    else:
        gids = [g["id"] for g in user["groups"]]
        if not gids: conn.close(); return JSONResponse([])
        cur.execute("SELECT id, name FROM ringorag.rag_groups WHERE id=ANY(%s) ORDER BY name", (gids,))
    groups = [dict(r) for r in cur.fetchall()]
    result = []
    for g in groups:
        cur.execute("""SELECT DISTINCT p.id, p.name, p.description FROM ringorag.rag_projects p
            LEFT JOIN ringorag.rag_project_groups pg ON pg.project_id=p.id
            WHERE pg.group_id=%s ORDER BY p.name""", (g["id"],))
        projects = []
        for p in cur.fetchall():
            cur.execute("SELECT doc_id, filename, chunk_count, indexed, indexed_at FROM ringorag.rag_documents WHERE project_id=%s ORDER BY indexed_at DESC", (p["id"],))
            docs = [dict(d) for d in cur.fetchall()]
            projects.append({"id": p["id"], "name": p["name"], "description": p.get("description", ""), "documents": docs})
        g["projects"] = projects
        result.append(g)
    conn.close()
    return JSONResponse(serial(result))

@app.get("/api/groups")
def api_groups(request: Request):
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    conn = get_conn(); cur = conn.cursor()
    if user["is_admin"]:
        cur.execute("SELECT g.id, g.name, COUNT(DISTINCT pg.project_id) as project_count FROM ringorag.rag_groups g LEFT JOIN ringorag.rag_project_groups pg ON pg.group_id=g.id GROUP BY g.id ORDER BY g.name")
    else:
        gids = [g["id"] for g in user["groups"]]
        cur.execute("SELECT g.id, g.name, COUNT(DISTINCT pg.project_id) as project_count FROM ringorag.rag_groups g LEFT JOIN ringorag.rag_project_groups pg ON pg.group_id=g.id WHERE g.id=ANY(%s) GROUP BY g.id ORDER BY g.name", (gids or [0],))
    groups = [dict(r) for r in cur.fetchall()]
    conn.close()
    return JSONResponse(serial({"groups": groups}))

@app.post("/api/groups")
async def create_group(request: Request):
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    body = await request.json()
    name = body.get("name", "").strip()
    if not name: return JSONResponse({"error": "name required"}, 400)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("INSERT INTO ringorag.rag_groups(name) VALUES(%s) RETURNING id", (name,))
    gid = cur.fetchone()["id"]; conn.commit(); conn.close()
    return JSONResponse({"id": gid, "name": name})

@app.delete("/api/groups/{gid}")
def delete_group(gid: int, request: Request):
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("DELETE FROM ringorag.rag_groups WHERE id=%s", (gid,)); conn.commit(); conn.close()
    return JSONResponse({"ok": True})

@app.get("/api/projects")
def api_projects(request: Request, group_id: Optional[int] = None):
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    conn = get_conn(); cur = conn.cursor()
    if group_id:
        cur.execute("SELECT p.id, p.name, p.description, p.created FROM ringorag.rag_projects p JOIN ringorag.rag_project_groups pg ON pg.project_id=p.id WHERE pg.group_id=%s ORDER BY p.name", (group_id,))
    else:
        cur.execute("SELECT id, name, description, created FROM ringorag.rag_projects ORDER BY name")
    projects = [dict(r) for r in cur.fetchall()]
    conn.close()
    return JSONResponse(serial({"projects": projects}))

@app.post("/api/projects")
async def create_project(request: Request):
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    body = await request.json()
    name = body.get("name","").strip(); gid = body.get("group_id")
    description = body.get("description", "").strip()
    if not name or not gid: return JSONResponse({"error": "name and group_id required"}, 400)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("INSERT INTO ringorag.rag_projects(name, description) VALUES(%s, %s) RETURNING id", (name, description))
    pid = cur.fetchone()["id"]
    cur.execute("INSERT INTO ringorag.rag_project_groups(project_id,group_id) VALUES(%s,%s) ON CONFLICT DO NOTHING", (pid, gid))
    conn.commit(); conn.close()
    return JSONResponse({"id": pid, "name": name, "description": description})

@app.put("/api/projects/{pid}")
async def update_project(pid: int, request: Request):
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    body = await request.json()
    name = body.get("name", "").strip()
    description = body.get("description", "").strip()
    if not name: return JSONResponse({"error": "name required"}, 400)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("UPDATE ringorag.rag_projects SET name=%s, description=%s WHERE id=%s", (name, description, pid))
    conn.commit(); conn.close()
    return JSONResponse({"ok": True})

@app.delete("/api/projects/{pid}")
def delete_project(pid: int, request: Request):
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("DELETE FROM ringorag.rag_projects WHERE id=%s", (pid,)); conn.commit(); conn.close()
    return JSONResponse({"ok": True})

@app.get("/api/documents")
def api_documents(request: Request, project_id: Optional[int] = None):
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    conn = get_conn(); cur = conn.cursor()
    pids = allowed_project_ids(user)
    if project_id:
        if pids is not None and project_id not in pids:
            conn.close(); return JSONResponse({"documents": []})
        cur.execute("SELECT doc_id, filename, mime_type, file_size, chunk_count, indexed, indexed_at, created_at, project_id FROM ringorag.rag_documents WHERE project_id=%s ORDER BY created_at DESC", (project_id,))
    else:
        if pids is None:
            cur.execute("SELECT doc_id, filename, mime_type, file_size, chunk_count, indexed, indexed_at, created_at, project_id FROM ringorag.rag_documents ORDER BY created_at DESC")
        else:
            cur.execute("SELECT doc_id, filename, mime_type, file_size, chunk_count, indexed, indexed_at, created_at, project_id FROM ringorag.rag_documents WHERE project_id=ANY(%s) ORDER BY created_at DESC", (pids or [0],))
    docs = [dict(r) for r in cur.fetchall()]
    conn.close()
    return JSONResponse(serial({"documents": docs}))

@app.post("/api/upload")
async def upload_file(request: Request, file: UploadFile = File(...), project_id: int = Form(...)):
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    content = await file.read()
    uid = str(uuid.uuid4())
    fname = f"{uid}_{file.filename}"
    fpath = os.path.join(STORAGE, fname)
    with open(fpath, "wb") as f: f.write(content)
    # Extract text using proper extraction (PDF, DOCX, TXT, etc.)
    try: text = extract_text(fpath, file.content_type)
    except: text = f"Binary file: {file.filename}"
    
    # BUG FIX #1: Split text into overlapping chunks before indexing
    chunks = chunk_text(text, chunk_size=2000, overlap=200)
    chunk_count = len(chunks)
    
    # Index in Haystack with all chunks
    indexed = False
    try:
        documents = [
            {
                "content": chunk,
                "meta": {
                    "filename": file.filename,
                    "project_id": project_id,
                    "doc_uuid": uid,
                    "chunk_index": i
                }
            }
            for i, chunk in enumerate(chunks)
        ]
        payload = {"documents": documents}
        r = requests.post(f"{HAYSTACK}/documents/index", json=payload, headers=haystack_headers(user), timeout=60)
        if r.ok: indexed = True
    except Exception as e: print("Haystack index error:", e)
    
    # Save to DB
    conn = get_conn(); cur = conn.cursor()
    from datetime import datetime
    # V4: Include file_size and created_at
    cur.execute("""INSERT INTO ringorag.rag_documents(doc_id, filename, mime_type, stored_path, project_id, indexed_at, chunk_count, indexed, uploaded_by, file_size, created_at)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING doc_id, stored_path, file_size""",
        (uid, file.filename, file.content_type, fpath, project_id,
         datetime.utcnow() if indexed else None, chunk_count, indexed, user["id"], len(content), datetime.utcnow()))
    row = cur.fetchone()
    doc_id = row["doc_id"]
    stored_path = row["stored_path"]
    file_size = row["file_size"]
    
    # Store chunks in ringorag.rag_chunks table with metadata
    for i, chunk in enumerate(chunks):
        chunk_id = str(uuid.uuid4())
        chunk_meta = {
            "filename": file.filename,
            "project_id": project_id,
            "doc_uuid": uid,
            "chunk_index": i
        }
        cur.execute("""INSERT INTO ringorag.rag_chunks(id, document_id, content, metadata)
            VALUES(%s, %s, %s, %s)""",
            (chunk_id, doc_id, chunk, json.dumps(chunk_meta)))
    
    conn.commit(); conn.close()
    return JSONResponse(serial({"doc_id": str(doc_id), "filename": file.filename, "indexed": indexed, "chunk_count": chunk_count, "file_size": file_size, "stored_path": stored_path}))

@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str, request: Request):
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    # V4: Admin-only check
    if not user["is_admin"]:
        return JSONResponse({"error": "admin only"}, 403)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT stored_path, project_id FROM ringorag.rag_documents WHERE doc_id=%s", (doc_id,))
    row = cur.fetchone()
    if not row: conn.close(); return JSONResponse({"error": "not found"}, 404)
    # Delete from Haystack
    try: requests.delete(f"{HAYSTACK}/documents", json={"filters": {"meta.doc_uuid": doc_id}}, headers=haystack_headers(user), timeout=10)
    except: pass
    # Delete file
    try: os.remove(row["stored_path"])
    except: pass
    # V4: Delete chunks
    cur.execute("DELETE FROM ringorag.rag_chunks WHERE document_id=%s", (doc_id,))
    cur.execute("DELETE FROM ringorag.rag_documents WHERE doc_id=%s", (doc_id,)); conn.commit(); conn.close()
    return JSONResponse({"ok": True, "message": "document deleted"})

@app.post("/api/search")
async def api_search(request: Request):
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    body = await request.json()
    query = body.get("query","").strip()
    top_k = body.get("top_k", 5)
    if not query: return JSONResponse({"results": []})
    try:
        r = requests.post(f"{HAYSTACK}/documents/search", json={"query": query, "top_k": top_k}, timeout=20)
        r.raise_for_status()
        raw = r.json()
        results = []
        pids = allowed_project_ids(user)
        for hit in raw.get("results", []):
            meta = hit.get("meta", {})
            pid = meta.get("project_id")
            doc_uuid = meta.get("doc_uuid")
            if pids is not None and pid not in pids: continue
            results.append({
                "content": hit.get("content",""),
                "score": hit.get("score",0),
                "filename": meta.get("filename",""),
                "project_id": pid,
                "doc_uuid": doc_uuid
            })
        return JSONResponse({"results": results})
    except Exception as e:
        return JSONResponse({"results": [], "error": str(e)})

@app.get("/api/stats")
def api_stats(request: Request):
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    conn = get_conn(); cur = conn.cursor()
    # V4: Real stats with chunks and disk usage
    pids = allowed_project_ids(user)
    if pids is None:
        # Admin: all data
        cur.execute("SELECT COUNT(*) as total_documents FROM ringorag.rag_documents")
        total_docs = cur.fetchone()["total_documents"]
        cur.execute("SELECT COUNT(*) as total_chunks FROM ringorag.rag_chunks")
        total_chunks = cur.fetchone()["total_chunks"]
        cur.execute("SELECT COUNT(*) as total_groups FROM ringorag.rag_groups")
        total_groups = cur.fetchone()["total_groups"]
        cur.execute("SELECT COUNT(*) as total_projects FROM ringorag.rag_projects")
        total_projects = cur.fetchone()["total_projects"]
        cur.execute("SELECT COALESCE(SUM(file_size), 0) as disk_usage_bytes FROM ringorag.rag_documents")
        disk_bytes = cur.fetchone()["disk_usage_bytes"] or 0
    else:
        # Non-admin: filtered by accessible projects
        if not pids:
            total_docs = total_chunks = total_groups = total_projects = disk_bytes = 0
        else:
            cur.execute("SELECT COUNT(*) as total_documents FROM ringorag.rag_documents WHERE project_id=ANY(%s)", (pids,))
            total_docs = cur.fetchone()["total_documents"]
            cur.execute("SELECT COUNT(*) as total_chunks FROM ringorag.rag_chunks WHERE document_id IN (SELECT doc_id FROM ringorag.rag_documents WHERE project_id=ANY(%s))", (pids,))
            total_chunks = cur.fetchone()["total_chunks"]
            cur.execute("SELECT COUNT(DISTINCT pg.group_id) as total_groups FROM ringorag.rag_project_groups pg WHERE pg.project_id=ANY(%s)", (pids,))
            total_groups = cur.fetchone()["total_groups"]
            cur.execute("SELECT COUNT(DISTINCT project_id) as total_projects FROM ringorag.rag_documents WHERE project_id=ANY(%s)", (pids,))
            total_projects = cur.fetchone()["total_projects"]
            cur.execute("SELECT COALESCE(SUM(file_size), 0) as disk_usage_bytes FROM ringorag.rag_documents WHERE project_id=ANY(%s)", (pids,))
            disk_bytes = cur.fetchone()["disk_usage_bytes"] or 0
    conn.close()
    disk_usage_mb = round(disk_bytes / (1024 * 1024), 2)
    return JSONResponse({
        "total_documents": total_docs,
        "total_chunks": total_chunks,
        "total_groups": total_groups,
        "total_projects": total_projects,
        "disk_usage_mb": disk_usage_mb
    })

# V4 New Endpoints ───────────────────────────────────────────────────────────────

@app.patch("/api/documents/{doc_id}/move")
async def move_document(doc_id: str, request: Request):
    """Move a document to a new project. Auth: admin OR uploaded_by == current_user"""
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    try:
        body = await request.json()
        new_project_id = body.get("project_id")
        if not new_project_id: return JSONResponse({"error": "project_id required"}, 400)
    except:
        return JSONResponse({"error": "invalid body"}, 400)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT doc_id, filename, project_id, uploaded_by FROM ringorag.rag_documents WHERE doc_id=%s", (doc_id,))
    doc = cur.fetchone()
    if not doc: conn.close(); return JSONResponse({"error": "document not found"}, 404)
    doc = dict(doc)
    if not user["is_admin"] and doc["uploaded_by"] != user["id"]: conn.close(); return JSONResponse({"error": "forbidden"}, 403)
    cur.execute("SELECT id FROM ringorag.rag_projects WHERE id=%s", (new_project_id,))
    if not cur.fetchone(): conn.close(); return JSONResponse({"error": "target project not found"}, 404)
    cur.execute("SELECT group_id FROM ringorag.rag_project_groups WHERE project_id=%s LIMIT 1", (new_project_id,))
    group_row = cur.fetchone()
    new_group_id = group_row["group_id"] if group_row else None
    cur.execute("UPDATE ringorag.rag_documents SET project_id=%s WHERE doc_id=%s", (new_project_id, doc_id))
    if new_group_id:
        cur.execute("UPDATE ringorag.rag_chunks SET metadata = jsonb_set(metadata, '{project_id}', %s) WHERE document_id=%s", (json.dumps(new_project_id), doc_id))
    conn.commit()
    cur.execute("SELECT doc_id, filename, mime_type, file_size, project_id, indexed, haystack_index_id, uploaded_by, created_at FROM ringorag.rag_documents WHERE doc_id=%s", (doc_id,))
    updated = dict(cur.fetchone())
    conn.close()
    return JSONResponse(serial({"message": "document moved", "document": updated}))

@app.post("/api/documents/{doc_id}/copy")
async def copy_document(doc_id: str, request: Request):
    """Copy a document to a new project (same file, same embeddings). Auth: admin OR uploaded_by == current_user"""
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    try:
        body = await request.json()
        target_project_id = body.get("project_id")
        if not target_project_id: return JSONResponse({"error": "project_id required"}, 400)
    except:
        return JSONResponse({"error": "invalid body"}, 400)
    
    conn = get_conn(); cur = conn.cursor()
    
    # Fetch source document
    cur.execute("""SELECT doc_id, filename, mime_type, stored_path, file_size, haystack_index_id, indexed, 
                   chunk_count, uploaded_by, created_at, indexed_at, project_id
                   FROM ringorag.rag_documents WHERE doc_id=%s""", (doc_id,))
    src_doc = cur.fetchone()
    if not src_doc: conn.close(); return JSONResponse({"error": "document not found"}, 404)
    src_doc = dict(src_doc)
    
    # Auth check
    if not user["is_admin"] and src_doc["uploaded_by"] != user["id"]:
        conn.close(); return JSONResponse({"error": "forbidden"}, 403)
    
    # Verify target project exists
    cur.execute("SELECT id FROM ringorag.rag_projects WHERE id=%s", (target_project_id,))
    if not cur.fetchone(): conn.close(); return JSONResponse({"error": "target project not found"}, 404)
    
    # Create copy with new doc_id
    new_doc_id = str(uuid.uuid4())
    cur.execute("""INSERT INTO ringorag.rag_documents(doc_id, filename, mime_type, stored_path, project_id, file_size, 
                   haystack_index_id, indexed, chunk_count, uploaded_by, created_at, indexed_at)
                   VALUES(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   RETURNING doc_id""",
        (new_doc_id, src_doc["filename"], src_doc["mime_type"], src_doc["stored_path"], target_project_id,
         src_doc["file_size"], src_doc["haystack_index_id"], src_doc["indexed"], src_doc["chunk_count"],
         src_doc["uploaded_by"], src_doc["created_at"], src_doc["indexed_at"]))
    
    # Copy ringorag.rag_chunks for the new document
    cur.execute("SELECT id, content, embedding, metadata FROM ringorag.rag_chunks WHERE document_id=%s", (doc_id,))
    chunks = cur.fetchall()
    for chunk in chunks:
        chunk = dict(chunk)
        new_chunk_id = str(uuid.uuid4())
        cur.execute("""INSERT INTO ringorag.rag_chunks(id, document_id, content, embedding, metadata)
                      VALUES(%s, %s, %s, %s, %s)""",
            (new_chunk_id, new_doc_id, chunk["content"], chunk["embedding"], chunk["metadata"]))
    
    conn.commit()
    
    # Fetch and return the new document
    cur.execute("""SELECT doc_id, filename, mime_type, file_size, project_id, indexed, 
                  haystack_index_id, uploaded_by, created_at FROM ringorag.rag_documents WHERE doc_id=%s""", (new_doc_id,))
    new_doc = dict(cur.fetchone())
    conn.close()
    
    return JSONResponse(serial({"message": "document copied", "document": new_doc}))

@app.get("/api/documents/{doc_id}/content")
def get_document_content(doc_id: str, request: Request):
    """Get extracted text content of a document."""
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT doc_id, filename, mime_type, stored_path, project_id FROM ringorag.rag_documents WHERE doc_id=%s", (doc_id,))
    doc = cur.fetchone()
    if not doc: conn.close(); return JSONResponse({"error": "document not found"}, 404)
    doc = dict(doc)
    pids = allowed_project_ids(user)
    if pids is not None and doc["project_id"] not in pids: conn.close(); return JSONResponse({"error": "forbidden"}, 403)
    conn.close()
    content = extract_text(doc["stored_path"], doc["mime_type"])
    return JSONResponse({"doc_id": str(doc["doc_id"]), "filename": doc["filename"], "mime_type": doc["mime_type"], "content": content})

@app.get("/api/documents/{doc_id}")
def get_document(doc_id: str, request: Request):
    """Get document metadata including indexed status and chunk count."""
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""SELECT d.doc_id, d.filename, d.mime_type, d.file_size, d.project_id,
        d.indexed, d.haystack_index_id, d.uploaded_by, d.created_at,
        COUNT(c.id) as chunk_count
        FROM ringorag.rag_documents d
        LEFT JOIN ringorag.rag_chunks c ON c.document_id = d.doc_id
        WHERE d.doc_id = %s
        GROUP BY d.doc_id""", (doc_id,))
    doc = cur.fetchone()
    if not doc: conn.close(); return JSONResponse({"error": "document not found"}, 404)
    doc = dict(doc)
    pids = allowed_project_ids(user)
    if pids is not None and doc["project_id"] not in pids: conn.close(); return JSONResponse({"error": "forbidden"}, 403)
    if doc["uploaded_by"]:
        cur.execute("SELECT username FROM ringorag.rag_users WHERE id=%s", (doc["uploaded_by"],))
        uploader = cur.fetchone()
        if uploader: doc["uploaded_by_username"] = uploader["username"]
    conn.close()
    return JSONResponse(serial(doc))

@app.get("/api/admin/users")
def admin_users(request: Request):
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("""SELECT u.id, u.username, u.is_admin, u.api_key, u.created,
        COALESCE(json_agg(json_build_object('id',g.id,'name',g.name)) FILTER (WHERE g.id IS NOT NULL), '[]') AS groups
        FROM ringorag.rag_users u
        LEFT JOIN ringorag.rag_user_groups_new ug ON ug.user_id=u.id
        LEFT JOIN ringorag.rag_groups g ON g.id=ug.group_id
        GROUP BY u.id ORDER BY u.id""")
    users = []
    for row in cur.fetchall():
        r = dict(row)
        r['groups'] = r['groups'] if isinstance(r['groups'], list) else json.loads(r['groups'])
        users.append(r)
    conn.close()
    return JSONResponse(serial({"users": users}))

@app.post("/api/admin/users")
async def create_user(request: Request):
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    body = await request.json()
    username = body.get("username","").strip(); pw = body.get("password","")
    is_admin = body.get("is_admin", False); group_ids = body.get("group_ids", [])
    if not username or not pw: return JSONResponse({"error": "username and password required"}, 400)
    pw_hash = bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()
    conn = get_conn(); cur = conn.cursor()
    cur.execute("INSERT INTO ringorag.rag_users(username,password_hash,is_admin) VALUES(%s,%s,%s) RETURNING id", (username, pw_hash, is_admin))
    uid = cur.fetchone()["id"]
    for gid in group_ids:
        cur.execute("INSERT INTO ringorag.rag_user_groups_new(user_id,group_id) VALUES(%s,%s) ON CONFLICT DO NOTHING", (uid, gid))
    conn.commit(); conn.close()
    return JSONResponse({"id": uid, "username": username})

@app.delete("/api/admin/users/{uid}")
def delete_user(uid: int, request: Request):
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    conn = get_conn(); cur = conn.cursor()
    cur.execute("DELETE FROM ringorag.rag_users WHERE id=%s AND id!=%s", (uid, user["id"])); conn.commit(); conn.close()
    return JSONResponse({"ok": True})

@app.post("/api/admin/users/{uid}/groups")
async def assign_user_groups(uid: int, request: Request):
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    body = await request.json()
    add = body.get("add", []); remove = body.get("remove", [])
    conn = get_conn(); cur = conn.cursor()
    for gid in add:
        cur.execute("INSERT INTO ringorag.rag_user_groups_new(user_id,group_id,assigned_by) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING", (uid, gid, user["id"]))
    for gid in remove:
        cur.execute("DELETE FROM ringorag.rag_user_groups_new WHERE user_id=%s AND group_id=%s", (uid, gid))
    conn.commit(); conn.close()
    return JSONResponse({"ok": True})

# ── API Key Management (Admin Only) ────────────────────────────────────────

@app.post("/api/admin/users/{uid}/regenerate-api-key")
def regenerate_api_key(uid: int, request: Request):
    """Generate a new random 32-hex API key for a user (admin only)."""
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    
    # Generate new 32-char hex key (128 bits of entropy)
    new_key = hashlib.sha256(os.urandom(32)).hexdigest()[:32]
    
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("UPDATE ringorag.rag_users SET api_key=%s WHERE id=%s", (new_key, uid))
        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        return JSONResponse({"error": f"database error: {str(e)}"}, 500)
    conn.close()
    
    return JSONResponse({"api_key": new_key})

@app.post("/api/admin/users/{uid}/set-api-key")
async def set_api_key(uid: int, request: Request):
    """Set API key manually (admin only). Validates: non-empty, unique, max 64 chars."""
    user = get_user(request)
    if not user or not user["is_admin"]: return JSONResponse({"error": "forbidden"}, 403)
    
    body = await request.json()
    api_key = body.get("api_key", "").strip()
    
    if not api_key:
        return JSONResponse({"error": "api_key cannot be empty"}, 400)
    if len(api_key) > 64:
        return JSONResponse({"error": "api_key must be max 64 characters"}, 400)
    
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("UPDATE ringorag.rag_users SET api_key=%s WHERE id=%s", (api_key, uid))
        conn.commit()
    except psycopg2.IntegrityError:
        conn.rollback()
        conn.close()
        return JSONResponse({"error": "api_key already in use (must be unique)"}, 409)
    except Exception as e:
        conn.rollback()
        conn.close()
        return JSONResponse({"error": f"database error: {str(e)}"}, 500)
    conn.close()
    
    return JSONResponse({"api_key": api_key})
