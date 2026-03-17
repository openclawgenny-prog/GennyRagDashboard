#!/usr/bin/env python3
"""
ingest.py — Ringorag INGEST pipeline.

Usage:
    python3 ingest.py "<raw_text>" [project_name]

Output: JSON with ingest result.
"""

import sys
import json
import re
import uuid
import psycopg2
import psycopg2.extras

# Allow running from any directory
sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
from utils import embed_text, haystack_index_doc, sha256_text, cosine_similarity
from llm import chat as llm_chat


# ── Task extraction helpers ────────────────────────────────────────────────────

_EXTRACT_TASKS_SYSTEM = (
    'Output ONLY a JSON array. Each item: {"title": "...", "deadline": "YYYY-MM-DD or null", '
    '"owner_name": "name or null"}. If no tasks, output []. No markdown, no explanation.'
)


def extract_tasks(text: str, project_name: str = None) -> list:
    """Extract tasks, deadlines, owners from raw text using LLM."""
    project_hint = f" (project: {project_name})" if project_name else ""
    prompt = f"Extract all tasks and action items from this text{project_hint}:\n\n\"\"\"{text}\"\"\""

    try:
        raw = llm_chat(
            prompt,
            system=_EXTRACT_TASKS_SYSTEM,
            model="github-copilot/gpt-5-mini",
            max_tokens=400,
            temperature=0,
        )
        # Strip markdown fences if present
        clean = raw.strip()
        clean = re.sub(r'^```[a-z]*\n?', '', clean)
        clean = re.sub(r'\n?```$', '', clean)
        clean = clean.strip()
        parsed = json.loads(clean)
        if isinstance(parsed, list) and len(parsed) > 0:
            return parsed
        # LLM returned [] — treat whole text as a task
        first_line = text.strip().split('\n')[0][:255]
        return [{"title": first_line, "deadline": None, "owner_name": None}]
    except Exception:
        # On any failure, fall back to first line
        first_line = text.strip().split('\n')[0][:255]
        return [{"title": first_line, "deadline": None, "owner_name": None}]


# ── Project classification ─────────────────────────────────────────────────────

def load_projects(conn) -> list:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT id, name, description, description_embedding
            FROM ringorag.rag_projects
            ORDER BY name
        """)
        rows = cur.fetchall()
    result = []
    for r in rows:
        emb = r["description_embedding"]
        if emb is not None and not isinstance(emb, list):
            # pgvector returns string repr like '[0.1,0.2,...]'
            emb = [float(x) for x in str(emb).strip('[]').split(',')]
        result.append({"id": r["id"], "name": r["name"], "description": r["description"], "embedding": emb})
    return result


def classify_project(input_embedding, projects, threshold=0.6, gap=0.15):
    """
    Returns (project, scores_list) or (None, scores_list) if ambiguous.
    """
    if not input_embedding:
        return None, []

    scored = []
    for p in projects:
        if p["embedding"]:
            sim = cosine_similarity(input_embedding, p["embedding"])
            scored.append({"id": p["id"], "name": p["name"], "similarity": sim})

    scored.sort(key=lambda x: x["similarity"], reverse=True)

    if not scored:
        return None, scored

    top = scored[0]
    second = scored[1]["similarity"] if len(scored) > 1 else 0.0

    if top["similarity"] > threshold and (top["similarity"] - second) > gap:
        return top, scored
    return None, scored


def resolve_owner(conn, owner_name: str):
    """Look up stakeholder id by semantic search, falling back to ILIKE. Returns id or None."""
    if not owner_name:
        return None

    # Try semantic search first
    try:
        from config import cfg as _cfg
        from utils import embed_text, cosine_similarity
        query_vec = embed_text(_cfg, owner_name)
        if query_vec:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, name, name_embedding::text FROM ringorag.stakeholders WHERE name_embedding IS NOT NULL"
                )
                rows = cur.fetchall()
            best_id, best_sim = None, 0.0
            for (sid, sname, emb_str) in rows:
                import json as _json
                vec = _json.loads(emb_str)
                sim = cosine_similarity(query_vec, vec)
                if sim > best_sim:
                    best_sim = sim
                    best_id = sid
            if best_id and best_sim > 0.5:
                return best_id
    except Exception as e:
        import logging as _logging
        _logging.getLogger(__name__).warning(f"resolve_owner semantic search failed: {e}")

    # Fallback: ILIKE
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM ringorag.stakeholders WHERE name ILIKE %s LIMIT 1",
            (f"%{owner_name}%",)
        )
        row = cur.fetchone()
        return row[0] if row else None


def dedup_check(conn, content_hash: str) -> bool:
    """Returns True if already ingested."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM ringorag.embeddings_log WHERE content_hash = %s LIMIT 1",
            (content_hash,)
        )
        return cur.fetchone() is not None


def insert_task(conn, project_id, title, owner_id, deadline, status, raw_text, haystack_doc_id, embedding):
    with conn.cursor() as cur:
        emb_str = None
        if embedding:
            emb_str = '[' + ','.join(str(x) for x in embedding) + ']'
        cur.execute("""
            INSERT INTO ringorag.tasks
              (project_id, title, owner_id, deadline, status, raw_text, haystack_doc_id, content_embedding, source_channel)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector, %s)
            RETURNING id
        """, (project_id, title, owner_id, deadline, status, raw_text, haystack_doc_id, emb_str, 'cli'))
        return cur.fetchone()[0]


def insert_embeddings_log(conn, source_type, source_id, content_hash):
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO ringorag.embeddings_log (source_type, source_id, content_hash)
            VALUES (%s, %s, %s)
            ON CONFLICT ON CONSTRAINT uq_embeddings_log_source DO NOTHING
        """, (source_type, source_id, content_hash))


def update_task_haystack_id(conn, task_id, haystack_doc_id):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE ringorag.tasks SET haystack_doc_id = %s WHERE id = %s",
            (haystack_doc_id, task_id)
        )


# ── Main ───────────────────────────────────────────────────────────────────────

def ingest(raw_text: str, project_name: str = None) -> dict:
    result = {
        "status": "ok",
        "project": None,
        "tasks_inserted": [],
        "pending_classification": False,
        "duplicates_skipped": 0,
        "errors": [],
    }

    conn = psycopg2.connect(**cfg.pg_connect)
    conn.autocommit = False

    try:
        projects = load_projects(conn)

        # Embed input text
        embedding = embed_text(cfg, raw_text)

        # Determine project
        assigned_project = None
        scores = []

        if project_name:
            # Manual override
            matched = [p for p in projects if p["name"].lower() == project_name.lower()]
            if matched:
                assigned_project = {"id": matched[0]["id"], "name": matched[0]["name"], "similarity": 1.0}
            else:
                result["errors"].append(f"Project '{project_name}' not found in ringorag.rag_projects")
                return result
        else:
            assigned_project, scores = classify_project(
                embedding, projects, cfg.classify_threshold
            )

        # Extract tasks
        tasks = extract_tasks(raw_text, project_name=project_name)

        if assigned_project:
            project_id = assigned_project["id"]
            result["project"] = assigned_project["name"]
        else:
            # Park in pending_classification
            tobe = next((p for p in projects if p["name"] == "ToBeClassified"), None)
            tobe_id = tobe["id"] if tobe else None
            top_candidates = [{"project_id": s["id"], "name": s["name"], "similarity_score": s["similarity"]} for s in scores[:3]]

            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO ringorag.pending_classification
                      (raw_text, source_channel, top_candidates, agent_question, status)
                    VALUES (%s, %s, %s::jsonb, %s, 'pending')
                    RETURNING id
                """, (
                    raw_text, 'cli', json.dumps(top_candidates),
                    "⚠️ Classification uncertain — which project does this belong to?"
                ))
                pending_id = cur.fetchone()[0]

            conn.commit()
            result["pending_classification"] = True
            result["pending_id"] = pending_id
            result["top_candidates"] = top_candidates
            return result

        # Process each extracted task
        for task in tasks:
            content_hash = sha256_text(raw_text + task["title"])

            if dedup_check(conn, content_hash):
                result["duplicates_skipped"] += 1
                continue

            owner_id = resolve_owner(conn, task.get("owner_name"))

            # Index to Haystack first (best effort)
            haystack_doc_id = None
            try:
                haystack_doc_id = haystack_index_doc(cfg, raw_text, meta={
                    "rag_group": cfg.rag_group,
                    "rag_tag": result["project"],
                    "source": "cli-ingest",
                })
            except Exception as e:
                result["errors"].append(f"Haystack index failed: {e} (continuing Postgres-only)")

            # Insert task
            task_id = insert_task(
                conn,
                project_id=project_id,
                title=task["title"],
                owner_id=owner_id,
                deadline=task.get("deadline"),
                status="todo",
                raw_text=raw_text,
                haystack_doc_id=haystack_doc_id,
                embedding=embedding,
            )

            # Log embedding
            insert_embeddings_log(conn, "task", task_id, content_hash)

            conn.commit()
            result["tasks_inserted"].append({"id": task_id, "title": task["title"], "haystack_doc_id": haystack_doc_id})

    except Exception as e:
        conn.rollback()
        result["status"] = "error"
        result["errors"].append(str(e))
        raise
    finally:
        conn.close()

    return result


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 ingest.py \"<raw_text>\" [project_name]", file=sys.stderr)
        sys.exit(1)

    raw = sys.argv[1]
    proj = sys.argv[2] if len(sys.argv) > 2 else None

    out = ingest(raw, proj)
    print(json.dumps(out, indent=2, default=str))
