import json
import os
import time
from typing import List, Optional

from fastapi import FastAPI, Request, Form, UploadFile, File, HTTPException, Depends, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from itsdangerous import URLSafeSerializer, BadSignature
import bcrypt
import psycopg2
import psycopg2.extras
from starlette.middleware.sessions import SessionMiddleware

# Config
BASE_DIR = os.path.dirname(__file__)
CONFIG_PATH = os.path.join(BASE_DIR, 'config.json')
with open(CONFIG_PATH) as f:
    CONFIG = json.load(f)
SECRET_KEY = CONFIG.get('secret_key','devsecret')
ADMIN_CREDENTIALS = CONFIG.get('admin', {})

app = FastAPI()
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY)

# Simple signer for cookies
signer = URLSafeSerializer(SECRET_KEY, salt='session')

DB_DSN = "host=localhost port=5432 dbname=vectordb user=andrei password=PostgressGreenCat1!"

LOGIN_HTML = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>RAG Dashboard — Login</title>
<script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-900 text-white min-h-screen flex items-center justify-center">
<form method="post" action="/login" class="bg-slate-800 p-8 rounded-lg border border-slate-700 w-80">
  <h2 class="text-xl font-bold text-indigo-400 mb-6 text-center">🗄️ RAG Dashboard</h2>
  <div class="mb-4">
    <label class="block text-sm text-slate-400 mb-1">Username</label>
    <input name="username" class="w-full p-2 bg-slate-700 rounded" required>
  </div>
  <div class="mb-6">
    <label class="block text-sm text-slate-400 mb-1">Password</label>
    <input type="password" name="password" class="w-full p-2 bg-slate-700 rounded" required>
  </div>
  <button type="submit" class="w-full py-2 bg-indigo-600 hover:bg-indigo-500 rounded font-semibold">Login</button>
</form>
</body></html>"""

# Ensure DB helper
def get_conn():
    conn = psycopg2.connect(DB_DSN)
    return conn

def serial(obj):
    """Recursively convert datetime/date/UUID to JSON-safe types."""
    if isinstance(obj, dict):
        return {k: serial(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [serial(i) for i in obj]
    if hasattr(obj, 'isoformat'):
        return obj.isoformat()
    return obj

# Sync admin from config to rag_users (upsert)
def sync_admin():
    username = ADMIN_CREDENTIALS.get('username','admin')
    password = ADMIN_CREDENTIALS.get('password','admin')
    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("INSERT INTO rag_users (username, password_hash, is_admin) VALUES (%s,%s,TRUE) ON CONFLICT (username) DO UPDATE SET password_hash=EXCLUDED.password_hash, is_admin=EXCLUDED.is_admin", (username, pw_hash))
    conn.commit()
    conn.close()

sync_admin()

# Auth helpers
def create_session(response: Response, user_id: int):
    token = signer.dumps({'user_id': user_id})
    response.set_cookie('session', token, httponly=True)

def clear_session(response: Response):
    response.delete_cookie('session')

def get_current_user(request: Request):
    token = request.cookies.get('session')
    if not token:
        return None
    try:
        data = signer.loads(token)
    except BadSignature:
        return None
    user_id = data.get('user_id')
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute('SELECT id, username, is_admin FROM rag_users WHERE id=%s', (user_id,))
    user = cur.fetchone()
    conn.close()
    return user

def require_auth(request: Request):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail='Unauthorized')
    return user

def require_admin(request: Request):
    user = require_auth(request)
    if not user.get('is_admin'):
        raise HTTPException(status_code=403, detail='Admin required')
    return user

# Routes
def build_dashboard_html():
    return r'''
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Genny RAG Dashboard</title>
<script src="https://cdn.tailwindcss.com"></script>
<style>
:root{
  --bg: #0a0a0f;
  --surface: #111118;
  --surface-el: #1a1a24;
  --border: #2a2a3a;
  --accent: #6366f1;
  --accent-hover: #818cf8;
  --success: #10b981;
  --danger: #ef4444;
  --text: #f1f5f9;
  --text-sec: #94a3b8;
  --text-muted: #475569;
}
html,body{height:100%}
body{background:var(--bg); color:var(--text); font-family: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial}
.app{min-height:100vh; display:flex}
.sidebar{width:260px; background:var(--surface); border-right:1px solid var(--border); padding:16px}
.main{flex:1; margin-left:260px}
.topbar{height:64px; display:flex; align-items:center; justify-content:space-between; padding:0 20px; border-bottom:1px solid var(--border); background:linear-gradient(90deg, rgba(17,17,24,0.6), rgba(17,17,24,0.4))}
.stats-chips{display:flex; gap:12px}
.card{background:var(--surface); border:1px solid rgba(255,255,255,0.03); padding:12px; border-radius:8px}
.groups-list{margin-top:12px; overflow:auto; max-height:calc(100vh - 180px)}
.group-item{display:flex; align-items:center; justify-content:space-between; padding:8px; border-radius:8px; transition:all .18s cubic-bezier(.2,.9,.3,1)}
.group-item:hover{background:rgba(255,255,255,0.02)}
.group-item.active{background:rgba(99,102,241,0.08); box-shadow:none; border-left:4px solid var(--accent);}
.project-list{margin-left:12px; margin-top:6px}
.tab-bar{display:flex; gap:8px}
.tab{padding:8px 12px; border-radius:8px; background:var(--surface); cursor:pointer; transition:all .15s}
.tab.active{background:linear-gradient(90deg,var(--accent),var(--accent-hover)); color:#072;}
.upload-zone{border:2px dashed var(--border); background:rgba(255,255,255,0.01); border-radius:12px; padding:18px; display:flex; align-items:center; justify-content:center; flex-direction:column; gap:8px}
.upload-zone.dragover{background:rgba(99,102,241,0.06); border-color:var(--accent)}
.skeleton{background:linear-gradient(90deg, rgba(255,255,255,0.02), rgba(255,255,255,0.04), rgba(255,255,255,0.02)); border-radius:6px; height:16px; animation:shimmer 1.4s infinite}
@keyframes shimmer{0%{background-position:-200px 0}100%{background-position:200px 0}}
.toast-wrap{position:fixed; top:16px; right:16px; display:flex; flex-direction:column; gap:8px; z-index:50}
.toast{background:var(--surface-el); padding:10px 14px; border-radius:8px; box-shadow:0 8px 24px rgba(2,6,23,0.6); border:1px solid var(--border); color:var(--text); min-width:200px; display:flex; align-items:center; justify-content:space-between}
.confirm-row{background:rgba(239,68,68,0.05); padding:8px; display:flex; gap:8px; align-items:center}
.search-result{background:var(--surface); border:1px solid var(--border); padding:12px; border-radius:10px; display:flex; gap:12px; align-items:flex-start}
.score-bar{height:8px; border-radius:6px; background:linear-gradient(90deg,var(--success),#f59e0b,#ef4444)}
.empty-state{display:flex; flex-direction:column; align-items:center; justify-content:center; padding:24px; color:var(--text-sec)}
.fade-enter{opacity:0; transform:translateY(6px)}
.fade-enter.fade-enter-active{opacity:1; transform:none; transition:all .18s}
</style>
</head>
<body>
<div class="app">
  <aside class="sidebar">
    <div style="display:flex;align-items:center;justify-content:space-between">
      <div style="font-weight:600">Groups</div>
      <button id="new-group" class="px-2 py-1" title="New group">+ New</button>
    </div>
    <div id="groups-list" class="groups-list"></div>
    <div style="margin-top:12px;font-size:12px;color:var(--text-sec)">+ New Group appears here. Hover a group to reveal +Project.</div>
  </aside>

  <div class="main">
    <div class="topbar">
      <div style="display:flex;align-items:center;gap:12px">
        <div style="font-size:20px">🗄️</div>
        <div>
          <div style="font-weight:600">Genny RAG Dashboard</div>
          <div id="top-sub" style="font-size:12px;color:var(--text-sec)">Loading...</div>
        </div>
      </div>
      <div style="display:flex;align-items:center;gap:12px">
        <div id="stats" class="stats-chips"></div>
        <div id="user-menu" style="display:flex;align-items:center;gap:8px">
          <div id="username" style="padding:6px 10px;border-radius:8px;background:var(--surface-el)"></div>
          <a href="/logout" style="color:var(--text-sec)">Logout</a>
        </div>
      </div>
    </div>

    <main style="padding:20px">
      <div class="tab-bar" style="margin-bottom:12px">
        <div class="tab active" data-tab="documents">Documents</div>
        <div class="tab" data-tab="search">Search</div>
        <div class="tab" data-tab="admin" id="admin-tab" style="display:none">Admin</div>
      </div>

      <div id="content-area">
        <section id="documents-view">
          <div id="breadcrumb" style="margin-bottom:12px;color:var(--text-sec)">Select a group & project</div>
          <div style="display:flex;gap:12px;margin-bottom:12px;align-items:center">
            <div style="flex:1">
              <div id="upload-zone" class="upload-zone">
                <div style="font-size:36px;color:var(--accent)">⤴</div>
                <div style="font-weight:600">Drag & drop documents or click to browse</div>
                <div style="font-size:12px;color:var(--text-sec)">Supported: pdf, txt, md, docx — 100MB limit</div>
                <input id="upload-input" type="file" style="display:none" />
                <div style="display:flex;gap:8px;margin-top:8px">
                  <select id="upload-project-select" class="card"></select>
                  <button id="upload-action" class="card" style="background:var(--accent);color:#fff;border:none">Upload</button>
                </div>
              </div>
            </div>
            <div style="width:320px">
              <div class="card">
                <div style="font-weight:600">Project Info</div>
                <div id="project-info" style="margin-top:8px;color:var(--text-sec)">No project selected</div>
              </div>
            </div>
          </div>

          <div class="card">
            <div style="overflow:auto">
              <table style="width:100%;border-collapse:collapse">
                <thead style="color:var(--text-sec);font-size:12px;text-align:left"><tr><th style="padding:8px">Filename</th><th style="padding:8px">Chunks</th><th style="padding:8px">Date</th><th style="padding:8px">Size</th><th style="padding:8px">Actions</th></tr></thead>
                <tbody id="documents-table"></tbody>
              </table>
            </div>
          </div>
        </section>

        <section id="search-view" style="display:none">
          <div style="display:flex;justify-content:center;margin:24px 0">
            <input id="search-input" placeholder="Search documents, projects or content..." style="width:60%;padding:12px;border-radius:12px;background:var(--surface-el);border:1px solid var(--border);color:var(--text)" />
            <select id="search-project-filter" style="margin-left:8px;padding:8px;border-radius:8px;background:var(--surface);border:1px solid var(--border)"></select>
            <button id="search-go" style="margin-left:8px;padding:10px;border-radius:8px;background:var(--accent);color:#fff">Search</button>
          </div>
          <div id="search-results" style="display:flex;flex-direction:column;gap:8px"></div>
        </section>

        <section id="admin-view" style="display:none">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
            <h3>Users</h3>
            <button id="new-user" class="card">+ New User</button>
          </div>
          <div class="card" style="margin-bottom:12px">
            <table style="width:100%"><thead style="color:var(--text-sec);font-size:12px"><tr><th style="padding:8px">User</th><th style="padding:8px">Groups</th><th style="padding:8px">Admin</th><th style="padding:8px">Actions</th></tr></thead><tbody id="users-table"></tbody></table>
          </div>

          <div style="display:flex;gap:12px">
            <div style="flex:1" class="card">
              <h4>Groups</h4>
              <div id="admin-groups"></div>
            </div>
            <div style="flex:1" class="card">
              <h4>Projects</h4>
              <div id="admin-projects"></div>
            </div>
          </div>
        </section>

      </div>
    </main>
  </div>
</div>

<div id="modal-root"></div>
<div class="toast-wrap" id="toasts"></div>

<script>
// State & helpers
let state = {user:null, groups:[], projectsByGroup:{}, activeGroup:null, activeProject:null, isAdmin:false};
function api(path, opts){ return fetch(path, opts).then(async r=>{ if(r.status===401){ window.location='/' ; throw new Error('unauthorized'); } if(r.headers.get('content-type')?.includes('application/json')) return r.json(); return r.text(); }) }

function toast(msg, opts={type:'info', timeout:3000, action:null}){
  const id = Math.random().toString(36).slice(2,9);
  const node = document.createElement('div'); node.className='toast'; node.id='toast-'+id; node.innerHTML = `<div>${msg}</div>`;
  if(opts.action){ const btn=document.createElement('button'); btn.textContent=opts.action.label; btn.onclick=()=>{ opts.action.cb(); node.remove(); }; node.style.marginLeft='12px'; node.style.background='transparent'; node.style.border='none'; node.style.color='var(--accent)'; node.style.cursor='pointer'; node.style.fontWeight='600'; node.appendChild(btn); }
  document.getElementById('toasts').appendChild(node);
  setTimeout(()=>{node.remove()}, opts.timeout);
}

function showSkeletonRows(target, count=4){ target.innerHTML=''; for(let i=0;i<count;i++){ const tr=document.createElement('tr'); tr.innerHTML=`<td style="padding:8px"><div class="skeleton" style="width:60%"></div></td><td style="padding:8px"><div class="skeleton" style="width:30%"></div></td><td style="padding:8px"><div class="skeleton" style="width:40%"></div></td><td style="padding:8px"><div class="skeleton" style="width:20%"></div></td><td style="padding:8px"><div class="skeleton" style="width:20%"></div></td>`; target.appendChild(tr);} }

// Initial parallel load
async function initialLoad(){ try{
  const [me, groups, stats] = await Promise.all([api('/api/me').catch(()=>null), api('/api/groups'), api('/api/stats')]);
  if(!me){ window.location='/'; return; }
  state.user = me; state.isAdmin = !!me.is_admin; document.getElementById('username').textContent = me.username; if(state.isAdmin) document.getElementById('admin-tab').style.display='inline-block';
  state.groups = groups; renderSidebar(); renderStats(stats);
  // auto expand first group
  if(state.groups.length) toggleGroup(state.groups[0].id, true);
}catch(e){ console.error(e); toast('Failed to load initial data',{timeout:6000}); }}

function renderStats(stats){ const sroot=document.getElementById('stats'); sroot.innerHTML=''; const items=[{k:'Projects',v:stats.projects},{k:'Documents',v:stats.documents},{k:'Groups',v:stats.groups}]; items.forEach(it=>{ const d=document.createElement('div'); d.className='card'; d.style.minWidth='110px'; d.innerHTML=`<div style="font-weight:600">${it.v}</div><div style="font-size:12px;color:var(--text-sec)">${it.k}</div>`; sroot.appendChild(d); }); document.getElementById('top-sub').textContent = `${stats.documents} docs · ${stats.projects} projects · ${stats.groups} groups` }

function renderSidebar(){ const root=document.getElementById('groups-list'); root.innerHTML=''; if(state.groups.length===0){ root.innerHTML=`<div class="empty-state"><div style="font-size:18px">No groups yet</div><div style="margin-top:8px;color:var(--text-sec)">Create a group to get started</div><button id="create-first" style="margin-top:12px;padding:8px 12px;background:var(--accent);border-radius:8px;color:#fff">Create group</button></div>`; document.getElementById('create-first').onclick=()=>openNewGroupModal(); return; }
  state.groups.forEach(g=>{
    const row = document.createElement('div'); row.className='group-item'; row.dataset.id=g.id; row.innerHTML = `<div style="display:flex;align-items:center;gap:8px"><div>📁</div><div style="font-weight:600">${g.name}</div></div><div style="display:flex;align-items:center;gap:6px"><div style="background:var(--accent);color:#fff;padding:2px 6px;border-radius:999px;font-size:12px">${g.project_count||0}</div><button class="add-proj" title="Add project">+</button></div>`;
    row.querySelector('.add-proj').onclick=(e)=>{ e.stopPropagation(); openNewProjectModal(g); };
    row.onmouseenter=()=>{ row.classList.add('hover'); };
    row.onmouseleave=()=>{ row.classList.remove('hover'); };
    row.onclick=()=> toggleGroup(g.id);
    root.appendChild(row);
  }); }

async function toggleGroup(groupId, expand=false){ const g = state.groups.find(x=>x.id==groupId); if(!g) return; // optimistic
  // mark active visual
  document.querySelectorAll('.group-item').forEach(el=>el.classList.remove('active'));
  const elem = Array.from(document.querySelectorAll('.group-item')).find(x=>x.dataset.id==String(groupId)); if(elem) elem.classList.add('active');
  state.activeGroup = g; document.getElementById('breadcrumb').textContent = g.name; // fetch projects for group if not cached
  if(!state.projectsByGroup[groupId]){
    const projRoot = document.getElementById('upload-project-select'); projRoot.innerHTML=''; const searchProj=document.getElementById('search-project-filter'); searchProj.innerHTML='<option value="">All projects</option>';
    const docsTable=document.getElementById('documents-table'); showSkeletonRows(docsTable,4);
    const projects = await api('/api/projects?group_id='+groupId);
    state.projectsByGroup[groupId] = projects;
    projects.forEach(p=>{ const opt = document.createElement('option'); opt.value=p.id; opt.textContent=p.name; projRoot.appendChild(opt); searchProj.appendChild(opt.cloneNode(true)); });
    // auto-select first project
    if(projects.length) selectProject(projects[0].id);
    else { docsTable.innerHTML = `<tr><td colspan="5" style="padding:16px"><div class="empty-state"><div style="font-size:16px">No projects in this group</div><div style="margin-top:6px;color:var(--text-sec)">Create a project to start adding documents</div><button style="margin-top:10px;padding:8px 10px;background:var(--accent);border-radius:8px;color:#fff" onclick="openNewProjectModal(${groupId})">Create project</button></div></td></tr>`; }
  } else { // already loaded
    const projects = state.projectsByGroup[groupId]; if(projects.length) selectProject(projects[0].id); }
}

function selectProject(projectId){ const projects = state.projectsByGroup[state.activeGroup.id]||[]; const p = projects.find(x=>x.id==projectId); if(!p) return; state.activeProject = p; document.getElementById('project-info').textContent = `${p.name} · ${p.doc_count||0} docs`; document.getElementById('breadcrumb').textContent = state.activeGroup.name + ' > ' + p.name; renderDocuments(); }

async function renderDocuments(){ const tbody = document.getElementById('documents-table'); tbody.innerHTML=''; if(!state.activeProject){ tbody.innerHTML=`<tr><td colspan="5" style="padding:12px;color:var(--text-sec)">Select a project to view documents</td></tr>`; return; }
  showSkeletonRows(tbody,3);
  const docs = await api('/api/documents?project_id='+state.activeProject.id);
  tbody.innerHTML=''; if(!docs.length){ tbody.innerHTML=`<tr><td colspan="5" style="padding:16px"><div class="empty-state"><div style="font-size:16px">No documents yet</div><div style="margin-top:6px;color:var(--text-sec)">Upload documents to get started</div></div></td></tr>`; return; }
  docs.forEach(d=>{
    const tr = document.createElement('tr'); tr.innerHTML = `<td style="padding:8px;font-weight:600">${d.filename}</td><td style="padding:8px">${d.chunk_count||0}</td><td style="padding:8px">${d.indexed_at||''}</td><td style="padding:8px">${d.size||'-'}</td><td style="padding:8px"><button class="open-doc">Open</button><button class="download-doc" style="margin-left:8px">Download</button><button class="delete-doc" style="margin-left:8px;color:var(--danger)">Delete</button></td>`;
    tbody.appendChild(tr);
    const del = tr.querySelector('.delete-doc'); del.onclick=()=>confirmDelete(d, tr);
  }); }

function confirmDelete(doc, row){ // insert inline confirm row
  const p = row.parentNode; const idx = Array.from(p.children).indexOf(row);
  const conf = document.createElement('tr'); conf.className='confirm-row'; conf.innerHTML = `<td colspan="5" style="padding:8px">Are you sure you want to delete <strong>${doc.filename}</strong>? <button id="conf-yes" style="margin-left:12px;background:var(--danger);color:#fff;padding:6px;border-radius:6px">Yes</button><button id="conf-no" style="margin-left:8px;padding:6px;border-radius:6px">No</button></td>`;
  if(row.nextSibling) p.insertBefore(conf, row.nextSibling); else p.appendChild(conf);
  conf.querySelector('#conf-no').onclick=()=>conf.remove(); conf.querySelector('#conf-yes').onclick=async ()=>{ try{ await api('/api/documents/'+doc.doc_id, {method:'DELETE'}); toast('Document deleted', {action:{label:'Undo', cb:()=>{ /* optimistic undo not implemented */}} , timeout:6000}); conf.remove(); await renderDocuments(); }catch(e){ toast('Delete failed',{timeout:6000}); conf.remove(); }}
}

// Upload zone behavior
const uploadZone = document.getElementById('upload-zone'); const uploadInput = document.getElementById('upload-input'); uploadZone.onclick=()=>uploadInput.click(); uploadInput.onchange=()=>{ showUploadPreview(); };
uploadZone.addEventListener('dragover', (e)=>{ e.preventDefault(); uploadZone.classList.add('dragover'); }); uploadZone.addEventListener('dragleave', ()=>uploadZone.classList.remove('dragover'));
uploadZone.addEventListener('drop', async (e)=>{ e.preventDefault(); uploadZone.classList.remove('dragover'); const f = e.dataTransfer.files[0]; if(!f){ toast('No file dropped'); return; } await doUpload(f); });

function showUploadPreview(){ const f = uploadInput.files[0]; if(!f) return; toast('Ready to upload: '+f.name, {timeout:3000}); }

async function doUpload(file){ if(!state.activeProject){ toast('Select a project first',{timeout:3000}); return; } const fd = new FormData(); fd.append('file', file); fd.append('project_id', state.activeProject.id);
  const res = await fetch('/api/upload', {method:'POST', body:fd}); if(res.ok){ const data = await res.json(); toast('Upload complete',{timeout:4000}); await renderDocuments(); await api('/api/stats').then(s=>renderStats(s)); } else { toast('Upload failed',{timeout:6000}); } }

// Search
document.getElementById('search-go').onclick=async ()=>{ const q=document.getElementById('search-input').value.trim(); if(!q){ toast('Enter query'); return; } const proj = document.getElementById('search-project-filter').value; const body={q:q}; if(proj) body.project_id=Number(proj); const res = await api('/api/search', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)}); const out=document.getElementById('search-results'); out.innerHTML=''; if(!res.results || res.results.length===0){ out.innerHTML=`<div class="empty-state"><div style="font-size:16px">No results for "${q}"</div><div style="margin-top:6px;color:var(--text-sec)">Try fewer words or check spelling</div></div>`; return; }
  res.results.forEach(r=>{ const card=document.createElement('div'); card.className='search-result'; card.innerHTML=`<div style="flex:1"><div style="font-weight:600">${r.filename||r.title}</div><div style="color:var(--text-sec);font-size:13px;margin-top:6px">${(r.content||'').slice(0,300)}</div></div><div style="width:120px"><div style="font-size:12px;color:var(--text-sec)">Score</div><div style="margin-top:6px"><div style="height:8px;background:linear-gradient(90deg, ${scoreColor(r.score||0)} , #f59e0b, #ef4444);border-radius:6px;width:${Math.min(100,Math.round((r.score||0)*100))}%"></div></div><div style="margin-top:8px;color:var(--text-sec);font-size:12px">Source: ${r.project_name||r.project_id||''}</div></div>`; out.appendChild(card); }); }

function scoreColor(s){ if(s>=0.7) return 'var(--success)'; if(s>=0.4) return '#f59e0b'; return 'var(--danger)'; }

// Tabs
document.querySelectorAll('.tab').forEach(t=>t.addEventListener('click', ()=>{ document.querySelectorAll('.tab').forEach(x=>x.classList.remove('active')); t.classList.add('active'); const tab=t.dataset.tab; document.getElementById('documents-view').style.display = tab==='documents'? 'block':'none'; document.getElementById('search-view').style.display = tab==='search'? 'block':'none'; document.getElementById('admin-view').style.display = tab==='admin'? 'block':'none'; }))

// Admin load
async function loadAdmin(){ if(!state.isAdmin) return; const users = await api('/api/admin/users'); const ut=document.getElementById('users-table'); ut.innerHTML=''; users.forEach(u=>{ const tr=document.createElement('tr'); tr.innerHTML=`<td style="padding:8px">${u.username}</td><td style="padding:8px">${(u.groups||[]).map(g=>`<span style="background:rgba(255,255,255,0.03);padding:4px;border-radius:6px;margin-right:6px">${g.name}</span>`).join('')}</td><td style="padding:8px">${u.is_admin? 'Yes':'No'}</td><td style="padding:8px"><button class="edit-user">Edit</button> <button class="del-user" style="color:var(--danger)">Delete</button></td>`; ut.appendChild(tr); tr.querySelector('.del-user').onclick=async ()=>{ openConfirm(`Delete user ${u.username}?`, async ()=>{ await api('/api/admin/users/'+u.id, {method:'DELETE'}); toast('User deleted'); await loadAdmin(); }) }; tr.querySelector('.edit-user').onclick=()=>openUserModal(u.id); }); renderAdminGroups(); renderAdminProjects(); }

async function renderAdminGroups(){ const root=document.getElementById('admin-groups'); root.innerHTML=''; state.groups.forEach(g=>{ const row=document.createElement('div'); row.style.display='flex'; row.style.justifyContent='space-between'; row.style.padding='8px'; row.style.alignItems='center'; row.innerHTML=`<div>${g.name}</div><div><button class="rename">Rename</button> <button class="del" style="color:var(--danger)">Delete</button></div>`; root.appendChild(row); row.querySelector('.del').onclick=()=>openConfirm(`Delete group ${g.name}?`, async ()=>{ await api('/api/groups/'+g.id, {method:'DELETE'}); toast('Group deleted'); await refresh(); }); row.querySelector('.rename').onclick=()=>{ const name=prompt('New name', g.name); if(!name) return; api('/api/groups', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name})}).then(()=>{ toast('Renamed'); refresh(); }) } }); }

async function renderAdminProjects(){ const root=document.getElementById('admin-projects'); root.innerHTML=''; const ps = await api('/api/projects'); ps.forEach(p=>{ const d=document.createElement('div'); d.style.padding='8px'; d.innerHTML=`<div style="display:flex;justify-content:space-between"><div>${p.name} <span style="color:var(--text-sec)">${(p.groups||[]).map(g=>g.name).join(', ')}</span></div><div><button onclick="openProjectModal(${p.id})">Edit</button></div></div>`; root.appendChild(d); }); }

// Modals & confirm
function openConfirm(msg, cb){ const m=document.createElement('div'); m.style.position='fixed'; m.style.inset='0'; m.style.display='flex'; m.style.alignItems='center'; m.style.justifyContent='center'; m.style.background='rgba(2,6,23,0.6)'; const card=document.createElement('div'); card.style.background='var(--surface-el)'; card.style.padding='18px'; card.style.borderRadius='10px'; card.innerHTML=`<div style="font-weight:600;margin-bottom:8px">${msg}</div><div style="display:flex;gap:8px;justify-content:flex-end"><button id="c-cancel">Cancel</button><button id="c-confirm" style="background:var(--danger);color:#fff;padding:6px 10px;border-radius:6px">Delete</button></div>`; m.appendChild(card); document.body.appendChild(m); m.querySelector('#c-cancel').onclick=()=>m.remove(); m.querySelector('#c-confirm').onclick=async ()=>{ await cb(); m.remove(); }; }

function openNewGroupModal(){ const name=prompt('Group name'); if(!name) return; api('/api/groups', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name})}).then(async ()=>{ toast('Group created'); await refresh(); }); }
function openNewProjectModal(group){ const name=prompt('Project name'); if(!name) return; api('/api/projects', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name, group_ids:[group.id]})}).then(async ()=>{ toast('Project created'); // optimistic reload
  state.projectsByGroup[group.id]=null; await toggleGroup(group.id,true); }); }
function openUserModal(id){ /* simplified modal for admin user create/edit */ const m=document.createElement('div'); m.style.position='fixed'; m.style.inset='0'; m.style.display='flex'; m.style.alignItems='center'; m.style.justifyContent='center'; m.style.background='rgba(2,6,23,0.6)'; const card=document.createElement('div'); card.style.background='var(--surface-el)'; card.style.padding='18px'; card.style.borderRadius='10px'; card.innerHTML=`<div style="font-weight:600;margin-bottom:8px">User</div><div style="display:flex;flex-direction:column;gap:8px"><input id="u-name" placeholder="Username"/><input id="u-pass" placeholder="Password"/></div><div style="display:flex;gap:8px;justify-content:flex-end;margin-top:12px"><button id="u-c">Cancel</button><button id="u-s" style="background:var(--accent);color:#fff;padding:6px 10px;border-radius:6px">Save</button></div>`; m.appendChild(card); document.body.appendChild(m); m.querySelector('#u-c').onclick=()=>m.remove(); m.querySelector('#u-s').onclick=async ()=>{ const name=m.querySelector('#u-name').value; const pass=m.querySelector('#u-pass').value; if(!name||!pass){ alert('username+password required'); return;} await api('/api/admin/users', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({username:name,password:pass,group_ids:[]})}); toast('User created'); m.remove(); await loadAdmin(); } }

// Refresh helpers
async function refresh(){ const stats = await api('/api/stats'); renderStats(stats); const groups = await api('/api/groups'); state.groups = groups; renderSidebar(); await loadAdmin(); }

// Start
initialLoad();
</script>
</body>
</html>
'''



LOGIN_PLACEHOLDER = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>RAG Dashboard</title>
<script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-900 text-white min-h-screen flex items-center justify-center">
<div class="text-center">
  <h1 class="text-3xl font-bold text-indigo-400 mb-4">🗄️ Genny RAG Dashboard</h1>
  <p class="text-slate-400">Full UI loading... API is ready.</p>
  <p class="text-slate-600 text-sm mt-4">Try: <a href="/api/groups" class="text-indigo-400">/api/groups</a> · 
  <a href="/api/stats" class="text-indigo-400">/api/stats</a></p>
</div>
</body></html>"""

@app.get('/', response_class=HTMLResponse)
def index(request: Request):
    user = get_current_user(request)
    if not user:
        return HTMLResponse(content=LOGIN_HTML)
    return HTMLResponse(content=build_dashboard_html())

@app.get('/api/me')
def api_me(request: Request):
    user = get_current_user(request)
    if not user:
        raise HTTPException(401, 'Unauthorized')
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('SELECT g.id, g.name FROM rag_groups g JOIN rag_user_groups ug ON g.id=ug.group_id WHERE ug.user_id=%s', (user['id'],))
    groups = [{'id': r[0], 'name': r[1]} for r in cur.fetchall()]
    conn.close()
    return {**user, 'groups': groups}

@app.post('/login')
def login(username: str = Form(...), password: str = Form(...)):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('SELECT id, password_hash FROM rag_users WHERE username=%s', (username,))
    row = cur.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=401, detail='Bad credentials')
    user_id, pw_hash = row
    if not pw_hash:
        raise HTTPException(status_code=401, detail='No password set')
    if not bcrypt.checkpw(password.encode(), pw_hash.encode()):
        raise HTTPException(status_code=401, detail='Bad credentials')
    # Set cookie on the response directly — avoid redirect (cookie loss bug)
    resp = HTMLResponse(content=build_dashboard_html())
    token = signer.dumps({'user_id': user_id})
    resp.set_cookie('session', token, httponly=False, samesite='lax', path='/')
    return resp

@app.get('/logout')
def logout(response: Response):
    clear_session(response)
    return RedirectResponse(url='/', status_code=302)

# Groups
@app.get('/api/groups')
def list_groups(request: Request):
    user = get_current_user(request)
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    # Admin sees all
    if user and user.get('is_admin'):
        cur.execute('SELECT g.id, g.name, COALESCE(pct.count,0) AS project_count, COALESCE(uct.count,0) AS user_count FROM rag_groups g LEFT JOIN (SELECT group_id, COUNT(*) FROM rag_project_groups GROUP BY group_id) pct ON pct.group_id=g.id LEFT JOIN (SELECT group_id, COUNT(*) FROM rag_user_groups GROUP BY group_id) uct ON uct.group_id=g.id ORDER BY g.name')
        groups = cur.fetchall()
    else:
        # For anonymous or regular users, show groups that the user belongs to or public? Requirement: regular user sees only projects that share >=1 group with user's groups. For groups listing, show all groups but with counts filtered? We'll show all groups but counts are global.
        cur.execute('SELECT g.id, g.name, COALESCE(pct.count,0) AS project_count, COALESCE(uct.count,0) AS user_count FROM rag_groups g LEFT JOIN (SELECT group_id, COUNT(*) FROM rag_project_groups GROUP BY group_id) pct ON pct.group_id=g.id LEFT JOIN (SELECT group_id, COUNT(*) FROM rag_user_groups GROUP BY group_id) uct ON uct.group_id=g.id ORDER BY g.name')
        groups = cur.fetchall()
    conn.close()
    return JSONResponse(serial([dict(g) for g in groups]))

@app.post('/api/groups')
async def create_group(request: Request):
    user = require_auth(request)
    payload = await request.json()
    name = payload.get('name', '').strip()
    if not name:
        raise HTTPException(status_code=400, detail='name required')
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('INSERT INTO rag_groups (name) VALUES (%s) RETURNING id, name', (name,))
    row = cur.fetchone()
    conn.commit()
    conn.close()
    return JSONResponse({'id': row[0], 'name': row[1]})

@app.delete('/api/groups/{group_id}')
def delete_group(group_id: int, request: Request):
    require_admin(request)
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('DELETE FROM rag_groups WHERE id=%s', (group_id,))
    conn.commit()
    conn.close()
    return JSONResponse({'ok': True})

# Projects
@app.get('/api/projects')
def list_projects(request: Request, group_id: Optional[int] = None):
    user = get_current_user(request)
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    params = []
    where = ''
    if group_id:
        where = 'WHERE g.id = %s'
        params.append(group_id)
    # Base query collects projects and their groups
    cur.execute(f"SELECT p.id, p.name, COALESCE(dc.count,0) AS doc_count FROM rag_projects p LEFT JOIN (SELECT project_id, COUNT(*) FROM rag_documents GROUP BY project_id) dc ON dc.project_id=p.id ORDER BY p.name")
    projects = cur.fetchall()
    # Attach groups for each project
    for p in projects:
        cur.execute('SELECT g.id, g.name FROM rag_groups g JOIN rag_project_groups rpg ON rpg.group_id=g.id WHERE rpg.project_id=%s', (p['id'],))
        p['groups'] = cur.fetchall()
    # Filter for non-admin users: only projects that share >=1 group with user's groups
    if not user or not user.get('is_admin'):
        if user:
            cur.execute('SELECT group_id FROM rag_user_groups WHERE user_id=%s', (user['id'],))
            user_groups = [r[0] for r in cur.fetchall()]
            def visible(p):
                return any(g['id'] in user_groups for g in p['groups'])
            projects = [p for p in projects if visible(p)]
        else:
            projects = []
    # If group_id filter applied, filter
    if group_id:
        projects = [p for p in projects if any(g['id']==group_id for g in p['groups'])]
    conn.close()
    return JSONResponse([p for p in projects])

@app.post('/api/projects')
async def create_project(request: Request):
    user = require_auth(request)
    payload = await request.json()
    name = payload.get('name', '').strip()
    group_ids = payload.get('group_ids', [])
    if not name:
        raise HTTPException(status_code=400, detail='name required')
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('INSERT INTO rag_projects (name) VALUES (%s) RETURNING id, name', (name,))
    proj = cur.fetchone()
    pid = proj[0]
    for gid in group_ids:
        cur.execute('INSERT INTO rag_project_groups (project_id, group_id) VALUES (%s,%s) ON CONFLICT DO NOTHING', (pid, gid))
    conn.commit()
    conn.close()
    return JSONResponse({'id': pid, 'name': proj[1]})

@app.put('/api/projects/{project_id}/groups')
async def update_project_groups(project_id: int, request: Request):
    user = require_auth(request)
    payload = await request.json()
    group_ids = payload.get('group_ids', [])
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('DELETE FROM rag_project_groups WHERE project_id=%s', (project_id,))
    for gid in group_ids:
        cur.execute('INSERT INTO rag_project_groups (project_id, group_id) VALUES (%s,%s) ON CONFLICT DO NOTHING', (project_id, gid))
    conn.commit()
    conn.close()
    return JSONResponse({'ok': True})

@app.delete('/api/projects/{project_id}')
def delete_project(project_id: int, request: Request):
    require_admin(request)
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('DELETE FROM rag_projects WHERE id=%s', (project_id,))
    conn.commit()
    conn.close()
    return JSONResponse({'ok': True})

# Documents (kept simple)
@app.get('/api/documents')
def list_documents(project_id: Optional[int] = None):
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    if project_id:
        cur.execute('SELECT * FROM rag_documents WHERE project_id=%s ORDER BY filename', (project_id,))
    else:
        cur.execute('SELECT * FROM rag_documents ORDER BY indexed_at DESC NULLS LAST')
    docs = cur.fetchall()
    conn.close()
    return JSONResponse(serial([dict(d) for d in docs]))

@app.post('/api/upload')
def upload_file(request: Request, file: UploadFile = File(...), project_id: int = Form(...)):
    user = require_auth(request)
    # Save to /mnt/data_disk/data/rag-docs/originals/
    import uuid, mimetypes
    doc_id = str(uuid.uuid4())
    ext = os.path.splitext(file.filename)[1]
    stored_path = f"/mnt/data_disk/data/rag-docs/originals/{doc_id}{ext}"
    os.makedirs(os.path.dirname(stored_path), exist_ok=True)
    content = file.file.read()
    with open(stored_path, 'wb') as f:
        f.write(content)
    mime_type = file.content_type or mimetypes.guess_type(file.filename)[0] or 'application/octet-stream'
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        'INSERT INTO rag_documents (doc_id, filename, mime_type, stored_path, project_id, chunk_count) VALUES (%s,%s,%s,%s,%s,%s)',
        (doc_id, file.filename, mime_type, stored_path, project_id, 0)
    )
    conn.commit()
    conn.close()
    # Kick off indexing via agent.py in background
    import subprocess, threading
    def index_bg():
        subprocess.run([
            'python3', '/home/andrei/.openclaw/workspace/skills/rag-service/agent.py',
            'index', '--file', stored_path, '--doc-id', doc_id
        ], capture_output=True)
    threading.Thread(target=index_bg, daemon=True).start()
    return JSONResponse({'doc_id': doc_id, 'filename': file.filename})

@app.delete('/api/documents/{doc_id}')
def delete_document(doc_id: int, request: Request):
    user = require_auth(request)
    # Allow delete if admin, else ensure user's groups intersect document's project groups
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('SELECT project_id FROM rag_documents WHERE doc_id=%s', (doc_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404)
    project_id = row[0]
    if not user.get('is_admin'):
        # check intersection
        cur.execute('SELECT group_id FROM rag_project_groups WHERE project_id=%s', (project_id,))
        proj_groups = [r[0] for r in cur.fetchall()]
        cur.execute('SELECT group_id FROM rag_user_groups WHERE user_id=%s', (user['id'],))
        user_groups = [r[0] for r in cur.fetchall()]
        if not set(proj_groups).intersection(set(user_groups)):
            conn.close()
            raise HTTPException(status_code=403)
    cur.execute('DELETE FROM rag_documents WHERE doc_id=%s', (doc_id,))
    conn.commit()
    conn.close()
    return JSONResponse({'ok': True})

# Admin - Users
@app.get('/api/admin/users')
def list_users(request: Request):
    require_admin(request)
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute('SELECT id, username, is_admin FROM rag_users ORDER BY username')
    users = cur.fetchall()
    for u in users:
        cur.execute('SELECT g.id, g.name FROM rag_groups g JOIN rag_user_groups rug ON rug.group_id=g.id WHERE rug.user_id=%s', (u['id'],))
        u['groups'] = cur.fetchall()
    conn.close()
    return JSONResponse(serial([dict(u) for u in users]))

@app.post('/api/admin/users')
async def create_user(request: Request):
    require_admin(request)
    payload = await request.json()
    username = payload.get('username', '').strip()
    password = payload.get('password', '')
    is_admin = bool(payload.get('is_admin', False))
    group_ids = payload.get('group_ids', [])
    if not username or not password:
        raise HTTPException(status_code=400, detail='username and password required')
    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('INSERT INTO rag_users (username, password_hash, is_admin) VALUES (%s,%s,%s) RETURNING id', (username, pw_hash, is_admin))
    uid = cur.fetchone()[0]
    for gid in group_ids:
        cur.execute('INSERT INTO rag_user_groups (user_id, group_id) VALUES (%s,%s) ON CONFLICT DO NOTHING', (uid, gid))
    conn.commit()
    conn.close()
    return JSONResponse({'id': uid, 'username': username})

@app.put('/api/admin/users/{user_id}')
async def update_user(user_id: int, request: Request):
    require_admin(request)
    payload = await request.json()
    username = payload.get('username')
    password = payload.get('password')
    is_admin = payload.get('is_admin')
    group_ids = payload.get('group_ids')
    conn = get_conn()
    cur = conn.cursor()
    if username:
        cur.execute('UPDATE rag_users SET username=%s WHERE id=%s', (username, user_id))
    if password:
        pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        cur.execute('UPDATE rag_users SET password_hash=%s WHERE id=%s', (pw_hash, user_id))
    if is_admin is not None:
        cur.execute('UPDATE rag_users SET is_admin=%s WHERE id=%s', (bool(is_admin), user_id))
    if group_ids is not None:
        cur.execute('DELETE FROM rag_user_groups WHERE user_id=%s', (user_id,))
        for gid in group_ids:
            cur.execute('INSERT INTO rag_user_groups (user_id, group_id) VALUES (%s,%s) ON CONFLICT DO NOTHING', (user_id, gid))
    conn.commit()
    conn.close()
    return JSONResponse({'ok': True})

@app.delete('/api/admin/users/{user_id}')
def delete_user(user_id: int, request: Request):
    require_admin(request)
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('DELETE FROM rag_users WHERE id=%s', (user_id,))
    conn.commit()
    conn.close()
    return JSONResponse({'ok': True})

# Stats and Search placeholders
@app.get('/api/stats')
def stats():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM rag_groups')
    groups = cur.fetchone()[0]
    cur.execute('SELECT COUNT(*) FROM rag_projects')
    projects = cur.fetchone()[0]
    cur.execute('SELECT COUNT(*) FROM rag_documents')
    docs = cur.fetchone()[0]
    conn.close()
    return JSONResponse({'groups': groups, 'projects': projects, 'documents': docs})

@app.post('/api/search')
async def search(request: Request):
    try:
        payload = await request.json()
    except:
        payload = {}
    query = payload.get('query') or payload.get('q', '')
    top_k = payload.get('top_k', 10)
    project_id = payload.get('project_id')
    if not query:
        return JSONResponse({'results': []})
    try:
        resp = requests.post('http://127.0.0.1:8000/documents/search',
                             json={'query': query, 'top_k': top_k}, timeout=10)
        results = resp.json().get('results', [])
    except Exception as e:
        results = []
    return JSONResponse({'results': results})

# Run as module with uvicorn
if __name__ == '__main__':
    import uvicorn
    uvicorn.run('app:app', host='0.0.0.0', port=8001, reload=True)
