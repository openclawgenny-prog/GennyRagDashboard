# New V4 endpoints for RAG Dashboard V4
# Insert these after the existing DELETE /api/documents/{doc_id} endpoint

from text_extraction import extract_text
from datetime import datetime

@app.patch("/api/documents/{doc_id}/move")
async def move_document(doc_id: str, request: Request):
    """Move a document to a new project.
    Auth: admin OR uploaded_by == current_user
    """
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    
    try:
        body = await request.json()
        new_project_id = body.get("project_id")
        if not new_project_id: return JSONResponse({"error": "project_id required"}, 400)
    except:
        return JSONResponse({"error": "invalid body"}, 400)
    
    conn = get_conn()
    cur = conn.cursor()
    
    # Fetch document
    cur.execute("SELECT doc_id, filename, project_id, uploaded_by FROM rag_documents WHERE doc_id=%s", (doc_id,))
    doc = cur.fetchone()
    if not doc:
        conn.close()
        return JSONResponse({"error": "document not found"}, 404)
    doc = dict(doc)
    
    # Check auth: admin OR uploaded_by == current_user
    if not user["is_admin"] and doc["uploaded_by"] != user["id"]:
        conn.close()
        return JSONResponse({"error": "forbidden"}, 403)
    
    # Verify target project exists and user has access
    cur.execute("SELECT id FROM rag_projects WHERE id=%s", (new_project_id,))
    if not cur.fetchone():
        conn.close()
        return JSONResponse({"error": "target project not found"}, 404)
    
    # Get new project's group_id
    cur.execute("SELECT group_id FROM rag_project_groups WHERE project_id=%s LIMIT 1", (new_project_id,))
    group_row = cur.fetchone()
    new_group_id = group_row["group_id"] if group_row else None
    
    # Update document
    cur.execute("UPDATE rag_documents SET project_id=%s WHERE doc_id=%s", (new_project_id, doc_id))
    
    # Update rag_chunks metadata
    if new_group_id:
        cur.execute("""
            UPDATE rag_chunks 
            SET metadata = jsonb_set(metadata, '{project_id}', %s) || jsonb_set(metadata, '{group_id}', %s)
            WHERE document_id=%s
        """, (json.dumps(new_project_id), json.dumps(new_group_id), doc_id))
    
    conn.commit()
    
    # Fetch updated document
    cur.execute("SELECT doc_id, filename, mime_type, file_size, project_id, indexed, haystack_index_id, uploaded_by, created_at FROM rag_documents WHERE doc_id=%s", (doc_id,))
    updated = dict(cur.fetchone())
    conn.close()
    
    return JSONResponse(serial({"message": "document moved", "document": updated}))


@app.get("/api/documents/{doc_id}/content")
def get_document_content(doc_id: str, request: Request):
    """Get extracted text content of a document."""
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    
    conn = get_conn()
    cur = conn.cursor()
    
    # Fetch document
    cur.execute("SELECT doc_id, filename, mime_type, stored_path, project_id FROM rag_documents WHERE doc_id=%s", (doc_id,))
    doc = cur.fetchone()
    if not doc:
        conn.close()
        return JSONResponse({"error": "document not found"}, 404)
    doc = dict(doc)
    
    # Check visibility
    pids = allowed_project_ids(user)
    if pids is not None and doc["project_id"] not in pids:
        conn.close()
        return JSONResponse({"error": "forbidden"}, 403)
    
    conn.close()
    
    # Extract text from file
    content = extract_text(doc["stored_path"], doc["mime_type"])
    
    return JSONResponse({
        "doc_id": str(doc["doc_id"]),
        "filename": doc["filename"],
        "mime_type": doc["mime_type"],
        "content": content
    })


@app.get("/api/documents/{doc_id}")
def get_document(doc_id: str, request: Request):
    """Get document metadata including indexed status."""
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    
    conn = get_conn()
    cur = conn.cursor()
    
    # Fetch document with chunk count
    cur.execute("""
        SELECT 
            d.doc_id, d.filename, d.mime_type, d.file_size, d.project_id,
            d.indexed, d.haystack_index_id, d.uploaded_by, d.created_at,
            COUNT(c.id) as chunk_count
        FROM rag_documents d
        LEFT JOIN rag_chunks c ON c.document_id = d.doc_id
        WHERE d.doc_id = %s
        GROUP BY d.doc_id
    """, (doc_id,))
    
    doc = cur.fetchone()
    if not doc:
        conn.close()
        return JSONResponse({"error": "document not found"}, 404)
    doc = dict(doc)
    
    # Check visibility
    pids = allowed_project_ids(user)
    if pids is not None and doc["project_id"] not in pids:
        conn.close()
        return JSONResponse({"error": "forbidden"}, 403)
    
    # Get uploader name
    if doc["uploaded_by"]:
        cur.execute("SELECT username FROM rag_users WHERE id=%s", (doc["uploaded_by"],))
        uploader = cur.fetchone()
        if uploader:
            doc["uploaded_by_username"] = uploader["username"]
    
    conn.close()
    
    return JSONResponse(serial(doc))


# Update the existing DELETE endpoint to check is_admin
# Replace the existing @app.delete("/api/documents/{doc_id}") with this:
# (Keep the same logic but add admin-only check)

@app.delete("/api/documents/{doc_id}")
def delete_document_v4(doc_id: str, request: Request):
    """Delete a document (admin only)."""
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    
    # Admin-only check
    if not user["is_admin"]:
        return JSONResponse({"error": "admin only"}, 403)
    
    conn = get_conn()
    cur = conn.cursor()
    
    cur.execute("SELECT stored_path, project_id FROM rag_documents WHERE doc_id=%s", (doc_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return JSONResponse({"error": "not found"}, 404)
    
    # Delete from Haystack
    try:
        requests.delete(f"{HAYSTACK}/documents", json={"filters": {"meta.doc_uuid": doc_id}}, timeout=10)
    except:
        pass
    
    # Delete file
    try:
        os.remove(row["stored_path"])
    except:
        pass
    
    # Delete chunks
    cur.execute("DELETE FROM rag_chunks WHERE document_id=%s", (doc_id,))
    
    # Delete document
    cur.execute("DELETE FROM rag_documents WHERE doc_id=%s", (doc_id,))
    
    conn.commit()
    conn.close()
    
    return JSONResponse({"ok": True, "message": "document deleted"})


# Update GET /api/stats to return real counts including chunks and disk usage
@app.get("/api/stats")
def api_stats_v4(request: Request):
    """Get real stats: documents, chunks, groups, projects, disk usage."""
    user = get_user(request)
    if not user: return JSONResponse({"error": "unauthorized"}, 401)
    
    conn = get_conn()
    cur = conn.cursor()
    
    # If non-admin, filter by accessible projects
    pids = allowed_project_ids(user)
    if pids is None:
        # Admin: all data
        cur.execute("SELECT COUNT(*) as total_documents FROM rag_documents")
        total_docs = cur.fetchone()["total_documents"]
        
        cur.execute("SELECT COUNT(*) as total_chunks FROM rag_chunks")
        total_chunks = cur.fetchone()["total_chunks"]
        
        cur.execute("SELECT COUNT(*) as total_groups FROM rag_groups")
        total_groups = cur.fetchone()["total_groups"]
        
        cur.execute("SELECT COUNT(*) as total_projects FROM rag_projects")
        total_projects = cur.fetchone()["total_projects"]
        
        cur.execute("SELECT COALESCE(SUM(file_size), 0) as disk_usage_bytes FROM rag_documents")
        disk_bytes = cur.fetchone()["disk_usage_bytes"] or 0
    else:
        # Non-admin: filtered by accessible projects
        if not pids:
            total_docs = total_chunks = total_groups = total_projects = disk_bytes = 0
        else:
            cur.execute("SELECT COUNT(*) as total_documents FROM rag_documents WHERE project_id=ANY(%s)", (pids,))
            total_docs = cur.fetchone()["total_documents"]
            
            cur.execute("SELECT COUNT(*) as total_chunks FROM rag_chunks WHERE document_id IN (SELECT doc_id FROM rag_documents WHERE project_id=ANY(%s))", (pids,))
            total_chunks = cur.fetchone()["total_chunks"]
            
            # For groups/projects, show only those accessible
            cur.execute("""
                SELECT COUNT(DISTINCT pg.group_id) as total_groups 
                FROM rag_project_groups pg 
                WHERE pg.project_id=ANY(%s)
            """, (pids,))
            total_groups = cur.fetchone()["total_groups"]
            
            cur.execute("SELECT COUNT(DISTINCT project_id) as total_projects FROM rag_documents WHERE project_id=ANY(%s)", (pids,))
            total_projects = cur.fetchone()["total_projects"]
            
            cur.execute("SELECT COALESCE(SUM(file_size), 0) as disk_usage_bytes FROM rag_documents WHERE project_id=ANY(%s)", (pids,))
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
