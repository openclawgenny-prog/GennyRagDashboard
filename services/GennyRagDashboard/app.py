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
  /* Simple dark theme tweaks */
  .sidebar::-webkit-scrollbar{height:8px;width:8px}
  .modal-backdrop{background:rgba(2,6,23,0.7)}
</style>
</head>
<body class="bg-slate-900 text-slate-100 min-h-screen">
  <div class="flex">
    <!-- Sidebar -->
    <aside class="sidebar w-60 bg-slate-800 border-r border-slate-700 min-h-screen p-4 fixed">
      <div class="flex items-center justify-between mb-4">
        <h3 class="text-sm font-semibold text-slate-200">GROUPS</h3>
        <button id="add-group-btn" title="Add group" class="text-indigo-400">+</button>
      </div>
      <div id="groups-list" class="space-y-2 overflow-auto" style="max-height:calc(100vh - 140px)"></div>
      <div class="mt-6 text-xs text-slate-400">Tip: click a group to filter projects. Click project to open.</div>
    </aside>

    <!-- Main content -->
    <div class="flex-1 ml-60">
      <!-- Top bar -->
      <header class="flex items-center justify-between px-6 py-4 border-b border-slate-700 bg-gradient-to-r from-slate-900 to-slate-800">
        <div class="flex items-center space-x-4">
          <div class="text-2xl">🗄️</div>
          <div>
            <div class="text-lg font-semibold text-indigo-300">Genny RAG Dashboard</div>
            <div id="top-stats" class="text-sm text-slate-400">Loading stats...</div>
          </div>
        </div>
        <div class="flex items-center space-x-4">
          <div id="user-badge" class="text-sm text-slate-300 px-3 py-1 rounded bg-slate-700">—</div>
          <a id="logout-link" href="/logout" class="text-slate-300 text-sm">Logout</a>
        </div>
      </header>

      <!-- Tabs and content -->
      <main class="p-6">
        <div class="mb-4">
          <nav class="flex space-x-2">
            <button class="tab-btn px-3 py-2 bg-slate-800 rounded text-slate-200" data-tab="documents">Documents</button>
            <button class="tab-btn px-3 py-2 bg-slate-800 rounded text-slate-200" data-tab="search">Search</button>
            <button id="admin-tab-btn" class="tab-btn px-3 py-2 bg-slate-800 rounded text-slate-200 hidden" data-tab="admin">Admin</button>
          </nav>
        </div>

        <section id="tab-documents" class="tab-panel">
          <div class="mb-4 text-sm text-slate-400" id="breadcrumb">Select a group & project</div>
          <div class="mb-4">
            <form id="upload-form" class="flex items-center space-x-2">
              <input id="upload-file" type="file" class="text-slate-200" />
              <select id="upload-project" class="bg-slate-700 text-slate-200 p-2 rounded"></select>
              <button type="button" id="upload-btn" class="px-3 py-2 bg-indigo-600 rounded">Upload</button>
            </form>
          </div>
          <div class="bg-slate-800 rounded border border-slate-700 overflow-auto">
            <table class="min-w-full text-sm">
              <thead class="text-slate-400">
                <tr class="text-left"><th class="p-3">Filename</th><th class="p-3">Chunks</th><th class="p-3">Indexed</th><th class="p-3">Actions</th></tr>
              </thead>
              <tbody id="documents-table" class="divide-y divide-slate-700"></tbody>
            </table>
          </div>
        </section>

        <section id="tab-search" class="tab-panel hidden">
          <div class="mb-4 flex space-x-2">
            <input id="search-q" class="flex-1 p-2 bg-slate-800 rounded text-slate-200" placeholder="Enter query..." />
            <select id="search-project" class="bg-slate-700 text-slate-200 p-2 rounded"><option value="">All projects</option></select>
            <button id="search-btn" class="px-3 py-2 bg-indigo-600 rounded">Search</button>
          </div>
          <div id="search-results" class="space-y-4"></div>
        </section>

        <section id="tab-admin" class="tab-panel hidden">
          <div class="mb-6 flex justify-between items-center">
            <h4 class="text-lg font-semibold">Users</h4>
            <button id="new-user-btn" class="px-3 py-2 bg-indigo-600 rounded">+ New User</button>
          </div>
          <div class="mb-6">
            <div class="bg-slate-800 rounded border border-slate-700 overflow-auto">
              <table class="min-w-full text-sm">
                <thead class="text-slate-400"><tr><th class="p-3">Username</th><th class="p-3">Groups</th><th class="p-3">Admin</th><th class="p-3">Actions</th></tr></thead>
                <tbody id="users-table" class="divide-y divide-slate-700"></tbody>
              </table>
            </div>
          </div>

          <div>
            <h4 class="text-lg font-semibold mb-2">Groups</h4>
            <div id="admin-groups" class="space-y-2 mb-4"></div>
            <h4 class="text-lg font-semibold mb-2">Projects</h4>
            <div id="admin-projects" class="space-y-2"></div>
          </div>
        </section>

      </main>
    </div>
  </div>

  <!-- Modals -->
  <div id="modal-root"></div>

<script>
// Basic SPA logic
let state = {user:null, groups:[], projects:[], activeGroup:null, activeProject:null, isAdmin:false};
function el(tag, cls, txt){const e=document.createElement(tag); if(cls) e.className=cls; if(txt!==undefined) e.textContent=txt; return e}

async function api(path, opts){
  const r = await fetch(path, opts);
  if(r.status===401){ window.location = '/'; throw 'unauth'; }
  return r.json();
}

async function loadMe(){
  try{ const me = await api('/api/me'); state.user=me; state.isAdmin = !!me.is_admin; document.getElementById('user-badge').textContent = me.username; if(state.isAdmin) document.getElementById('admin-tab-btn').classList.remove('hidden'); }catch(e){console.warn(e)}
}

async function loadStats(){ const s = await api('/api/stats'); document.getElementById('top-stats').textContent = `${s.documents} docs · ${s.projects} projects · ${s.groups} groups`; }

async function loadGroups(){ const gs = await api('/api/groups'); state.groups = gs; renderGroups(); renderAdminGroups(); }

function renderGroups(){ const root=document.getElementById('groups-list'); root.innerHTML=''; state.groups.forEach(g=>{
  const li = document.createElement('div'); li.className='bg-slate-700 p-2 rounded flex items-center justify-between';
  const left = document.createElement('div'); left.className='flex items-center space-x-2';
  const title = el('div','text-slate-200 font-medium', g.name);
  title.style.cursor='pointer'; title.onclick = ()=>{onSelectGroup(g)};
  left.appendChild(title);
  li.appendChild(left);
  const actions = document.createElement('div');
  const plus = el('button','text-indigo-400', '+'); plus.title='Add project in group'; plus.onclick = ()=>onAddProjectPrompt(g);
  actions.appendChild(plus);
  li.appendChild(actions);
  root.appendChild(li);
}); }

async function onSelectGroup(g){ state.activeGroup = g; state.activeProject = null; await loadProjects(g.id); renderBreadcrumb(); }

async function loadProjects(group_id){ const ps = await api('/api/projects?group_id='+group_id); state.projects = ps; renderProjectSelector(); renderDocumentsTable(); }

function renderProjectSelector(){ const sel = document.getElementById('upload-project'); sel.innerHTML=''; const sp=document.getElementById('search-project'); sp.innerHTML='<option value="">All projects</option>';
  state.projects.forEach(p=>{ const o = document.createElement('option'); o.value=p.id; o.textContent=p.name; sel.appendChild(o); const o2=o.cloneNode(true); sp.appendChild(o2); }); }

async function renderDocumentsTable(){ const tbody = document.getElementById('documents-table'); tbody.innerHTML=''; if(!state.activeGroup) return; // no group selected
  // If no project selected, show none
  if(!state.activeProject){ tbody.innerHTML='<tr><td class="p-4 text-slate-400" colspan="4">Select a project to view documents</td></tr>'; return; }
  const docs = await api('/api/documents?project_id='+state.activeProject.id);
  docs.forEach(d=>{
    const tr = document.createElement('tr'); tr.className='hover:bg-slate-700';
    tr.innerHTML = `<td class="p-3">${d.filename}</td><td class="p-3">${d.chunk_count||0}</td><td class="p-3">${d.indexed_at||''}</td><td class="p-3"><button data-id="${d.doc_id}" class="delete-doc text-red-400">Delete</button></td>`;
    tbody.appendChild(tr);
  });
  document.querySelectorAll('.delete-doc').forEach(b=>b.onclick=async (ev)=>{ const id=b.getAttribute('data-id'); if(!confirm('Delete document?')) return; await api('/api/documents/'+id, {method:'DELETE'}); await refresh(); });
}

function renderBreadcrumb(){ const bc=document.getElementById('breadcrumb'); const g = state.activeGroup; const p = state.activeProject; if(!g) bc.textContent='Select a group & project'; else bc.textContent = g.name + (p?(' > '+p.name):''); }

async function onAddProjectPrompt(group){ const name = prompt('Project name:'); if(!name) return; await api('/api/projects', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name:name, group_ids:[group.id]})}); await loadGroups(); }

async function onSelectProject(p){ state.activeProject = p; renderBreadcrumb(); renderProjectSelector(); await renderDocumentsTable(); }

// Upload
document.getElementById('upload-btn').onclick = async ()=>{
  const file = document.getElementById('upload-file').files[0]; const proj = document.getElementById('upload-project').value; if(!file || !proj){ alert('Select file and project'); return; }
  const fd = new FormData(); fd.append('file', file); fd.append('project_id', proj);
  const res = await fetch('/api/upload', {method:'POST', body: fd}); if(res.status===200) { alert('Uploaded'); await renderDocumentsTable(); await loadStats(); }
};

// Search
document.getElementById('search-btn').onclick = async ()=>{
  const q = document.getElementById('search-q').value; const proj = document.getElementById('search-project').value; if(!q) { alert('Enter query'); return; }
  const body = {q: q}; if(proj) body.project_id = Number(proj); const res = await api('/api/search', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  const out = document.getElementById('search-results'); out.innerHTML=''; (res.results||[]).forEach(r=>{
    const card = document.createElement('div'); card.className='p-3 bg-slate-800 rounded border border-slate-700';
    card.innerHTML = `<div class="text-slate-200 font-semibold">${r.filename||r.title||'Result'}</div><div class="text-slate-400 text-sm mt-1">Score: ${r.score||'-'}</div><div class="text-slate-300 text-sm mt-2">${r.content? r.content.substring(0,300): ''}</div><div class="text-slate-400 text-xs mt-2">Source: ${r.project_id||''}</div>`;
    out.appendChild(card);
  });
};

// Tabs
document.querySelectorAll('.tab-btn').forEach(b=>b.onclick=()=>{ document.querySelectorAll('.tab-panel').forEach(p=>p.classList.add('hidden')); document.getElementById('tab-'+b.dataset.tab).classList.remove('hidden'); document.querySelectorAll('.tab-btn').forEach(x=>x.classList.remove('bg-indigo-600')); b.classList.add('bg-indigo-600'); });
// Activate default
document.querySelector('.tab-btn[data-tab="documents"]').click();

// Admin UI
async function loadAdmin(){ if(!state.isAdmin) return; const users = await api('/api/admin/users'); const ut=document.getElementById('users-table'); ut.innerHTML=''; users.forEach(u=>{
  const tr = document.createElement('tr'); tr.innerHTML = `<td class="p-3">${u.username}</td><td class="p-3">${(u.groups||[]).map(g=>`<span class=\"px-2 py-1 mr-1 rounded bg-slate-700 text-slate-200\">${g.name}</span>`).join('')}</td><td class="p-3">${u.is_admin? 'Yes':'No'}</td><td class="p-3"><button data-id="${u.id}" class="edit-user text-indigo-300 mr-2">Edit</button><button data-id="${u.id}" class="delete-user text-red-400">Delete</button></td>`;
  ut.appendChild(tr);
}); document.querySelectorAll('.delete-user').forEach(b=>b.onclick=async ()=>{ if(!confirm('Delete user?')) return; await api('/api/admin/users/'+b.getAttribute('data-id'), {method:'DELETE'}); await loadAdmin(); }); document.querySelectorAll('.edit-user').forEach(b=>b.onclick=async ()=>{ const id=b.getAttribute('data-id'); openUserModal(id); });
  renderAdminProjects(); }

async function renderAdminGroups(){ const root = document.getElementById('admin-groups'); if(!root) return; root.innerHTML=''; state.groups.forEach(g=>{
  const row = document.createElement('div'); row.className='flex items-center justify-between bg-slate-700 p-2 rounded'; row.innerHTML = `<div>${g.name}</div><div><button class=\"rename-group text-indigo-300 mr-2\" data-id=\"${g.id}\">Rename</button><button class=\"delete-group text-red-400\" data-id=\"${g.id}\">Delete</button></div>`;
  root.appendChild(row);
}); document.querySelectorAll('.delete-group').forEach(b=>b.onclick=async ()=>{ if(!confirm('Delete group?')) return; await api('/api/groups/'+b.getAttribute('data-id'), {method:'DELETE'}); await refresh(); }); document.querySelectorAll('.rename-group').forEach(b=>b.onclick=async ()=>{ const id=b.getAttribute('data-id'); const name=prompt('New name'); if(!name) return; await api('/api/groups', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name})}); await refresh(); }); }

async function renderAdminProjects(){ const root = document.getElementById('admin-projects'); root.innerHTML=''; const ps = await api('/api/projects'); ps.forEach(p=>{
  const d = document.createElement('div'); d.className='bg-slate-700 p-2 rounded flex items-center justify-between'; d.innerHTML = `<div>${p.name} <span class=\"text-slate-400 text-xs\">${(p.groups||[]).map(g=>g.name).join(', ')}</span></div><div><button class=\"edit-proj text-indigo-300\" data-id=\"${p.id}\">Edit</button></div>`;
  root.appendChild(d);
}); document.querySelectorAll('.edit-proj').forEach(b=>b.onclick=async ()=>{ const id=b.getAttribute('data-id'); openProjectModal(id); }); }

// User modal
function openUserModal(id){ const modal = document.createElement('div'); modal.className='fixed inset-0 modal-backdrop flex items-center justify-center'; modal.innerHTML = `<div class=\"bg-slate-900 p-6 rounded w-96\"><h3 class=\"text-lg mb-2\">${id? 'Edit':'New'} User</h3><div id=\"user-modal-form\"></div><div class=\"mt-4 flex justify-end space-x-2\"><button id=\"user-save\" class=\"px-3 py-2 bg-indigo-600 rounded\">Save</button><button id=\"user-cancel\" class=\"px-3 py-2 bg-slate-700 rounded\">Cancel</button></div></div>`;
  document.getElementById('modal-root').appendChild(modal);
  document.getElementById('user-cancel').onclick=()=>modal.remove();
  (async ()=>{
    const groups = state.groups; let user=null; if(id) user = (await api('/api/admin/users')).find(u=>u.id==id);
    const form = document.getElementById('user-modal-form'); form.innerHTML = `<div class=\"mb-2\"><label class=\"block text-sm\">Username</label><input id=\"mu-username\" class=\"w-full p-2 bg-slate-800 rounded\" value=\"${user?user.username:''}\"></div><div class=\"mb-2\"><label class=\"block text-sm\">Password${id? ' (leave blank to keep)': ''}</label><input id=\"mu-password\" type=\"password\" class=\"w-full p-2 bg-slate-800 rounded\"></div><div class=\"mb-2\"><label class=\"block text-sm\">Groups</label><div>${groups.map(g=>`<label class=\\"mr-2 text-sm\\"><input class=\\"group-chk\\" type=\\"checkbox\\" value=\\"${g.id}\\"> ${g.name}</label>`).join('')}</div></div><div class=\"mb-2\"><label><input id=\"mu-admin\" type=\"checkbox\"/> Is admin</label></div>`;
    if(user){ user.groups.forEach(gg=>{ const c = Array.from(form.querySelectorAll('.group-chk')).find(x=>x.value==gg.id); if(c) c.checked=true; document.getElementById('mu-admin').checked = user.is_admin; }) }
    document.getElementById('user-save').onclick=async ()=>{
      const payload = {username: document.getElementById('mu-username').value, password: document.getElementById('mu-password').value || undefined, is_admin: document.getElementById('mu-admin').checked, group_ids: Array.from(form.querySelectorAll('.group-chk')).filter(x=>x.checked).map(x=>Number(x.value)) };
      if(id){ await api('/api/admin/users/'+id, {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)}); } else { await api('/api/admin/users', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)}); }
      modal.remove(); await loadAdmin();
    }
  })();
}

function openProjectModal(id){ const modal = document.createElement('div'); modal.className='fixed inset-0 modal-backdrop flex items-center justify-center'; modal.innerHTML = `<div class=\"bg-slate-900 p-6 rounded w-96\"><h3 class=\"text-lg mb-2\">Edit Project</h3><div id=\"proj-modal-form\"></div><div class=\"mt-4 flex justify-end space-x-2\"><button id=\"proj-save\" class=\"px-3 py-2 bg-indigo-600 rounded\">Save</button><button id=\"proj-cancel\" class=\"px-3 py-2 bg-slate-700 rounded\">Cancel</button></div></div>`;
  document.getElementById('modal-root').appendChild(modal);
  document.getElementById('proj-cancel').onclick=()=>modal.remove();
  (async ()=>{ const groups = state.groups; const p = (await api('/api/projects')).find(x=>x.id==id);
    const form = document.getElementById('proj-modal-form'); form.innerHTML = `<div class=\"mb-2\"><label class=\"block text-sm\">Name</label><input id=\"mp-name\" class=\"w-full p-2 bg-slate-800 rounded\" value=\"${p.name}\"></div><div class=\"mb-2\"><label class=\"block text-sm\">Groups</label><div>${groups.map(g=>`<label class=\\"mr-2 text-sm\\"><input class=\\"proj-group-chk\\" type=\\"checkbox\\" value=\\"${g.id}\\"> ${g.name}</label>`).join('')}</div></div>`;
    p.groups.forEach(g=>{ const c = Array.from(form.querySelectorAll('.proj-group-chk')).find(x=>x.value==g.id); if(c) c.checked=true; });
    document.getElementById('proj-save').onclick=async ()=>{ const payload={group_ids: Array.from(form.querySelectorAll('.proj-group-chk')).filter(x=>x.checked).map(x=>Number(x.value))}; await api('/api/projects/'+id+'/groups', {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)}); modal.remove(); await refresh(); }
  })(); }

async function refresh(){ await loadStats(); await loadGroups(); await loadAdmin(); renderProjectSelector(); renderBreadcrumb(); if(state.activeProject) await renderDocumentsTable(); }

async function bootstrap(){ await loadMe(); await loadStats(); await loadGroups(); // preload projects user can see
  // attach events
  document.getElementById('add-group-btn').onclick=async ()=>{ const name = prompt('Group name:'); if(!name) return; await api('/api/groups', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name})}); await refresh(); };
  document.getElementById('new-user-btn').onclick=()=>openUserModal(null);
  // click first group if present
  if(state.groups.length){ onSelectGroup(state.groups[0]); }
  await loadAdmin();
}

bootstrap();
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
    return JSONResponse([dict(g) for g in groups])

@app.post('/api/groups')
def create_group(request: Request):
    user = require_auth(request)
    # Any authenticated user can create group
    data = request.json() if hasattr(request, 'json') else None
    # FastAPI Request body easier via Form/Body but keep simple
    try:
        payload = request.json()
    except:
        payload = None
    if not payload:
        raise HTTPException(status_code=400, detail='Invalid body')
    name = payload.get('name')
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
def create_project(request: Request):
    user = require_auth(request)
    payload = request.json() if hasattr(request, 'json') else None
    try:
        payload = request.json()
    except:
        payload = None
    if not payload:
        raise HTTPException(status_code=400, detail='Invalid body')
    name = payload.get('name')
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
def update_project_groups(project_id: int, request: Request):
    user = require_auth(request)
    payload = request.json() if hasattr(request, 'json') else None
    try:
        payload = request.json()
    except:
        payload = None
    if payload is None:
        raise HTTPException(status_code=400, detail='Invalid body')
    group_ids = payload.get('group_ids', [])
    conn = get_conn()
    cur = conn.cursor()
    # replace assignments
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
    return JSONResponse([dict(d) for d in docs])

@app.post('/api/upload')
def upload_file(request: Request, file: UploadFile = File(...), project_id: int = Form(...)):
    # save file to uploads and create rag_documents entry
    uploads_dir = os.path.join(BASE_DIR, 'uploads')
    os.makedirs(uploads_dir, exist_ok=True)
    dest = os.path.join(uploads_dir, file.filename)
    with open(dest, 'wb') as f:
        f.write(file.file.read())
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('INSERT INTO rag_documents (filename, project_id, chunk_count, indexed_at) VALUES (%s,%s,%s,now()) RETURNING doc_id', (file.filename, project_id, 0))
    doc_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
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
    return JSONResponse([dict(u) for u in users])

@app.post('/api/admin/users')
def create_user(request: Request):
    require_admin(request)
    try:
        payload = request.json()
    except:
        payload = None
    if not payload:
        raise HTTPException(status_code=400)
    username = payload.get('username')
    password = payload.get('password')
    is_admin = bool(payload.get('is_admin', False))
    group_ids = payload.get('group_ids', [])
    if not username or not password:
        raise HTTPException(status_code=400)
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
def update_user(user_id: int, request: Request):
    require_admin(request)
    try:
        payload = request.json()
    except:
        payload = None
    if payload is None:
        raise HTTPException(status_code=400)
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
def search(request: Request):
    try:
        payload = request.json()
    except:
        payload = None
    q = payload.get('q') if payload else None
    if not q:
        return JSONResponse({'results': []})
    # Placeholder: search by filename
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT * FROM rag_documents WHERE filename ILIKE %s", (f'%{q}%',))
    res = cur.fetchall()
    conn.close()
    return JSONResponse({'results': [dict(r) for r in res]})

# Run as module with uvicorn
if __name__ == '__main__':
    import uvicorn
    uvicorn.run('app:app', host='0.0.0.0', port=8001, reload=True)
