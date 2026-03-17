#!/usr/bin/env python3
"""
query.py — Ringorag QUERY pipeline.

Usage:
    python3 query.py "<question>" [project_name]

Output: JSON with answer, sources, tasks, events
"""

import sys
import json
import psycopg2
import psycopg2.extras

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
from utils import embed_text, haystack_search as _haystack_search, cosine_similarity


def load_projects(conn) -> list:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT id, name, description_embedding FROM ringorag.rag_projects ORDER BY name")
        rows = cur.fetchall()
    result = []
    for r in rows:
        emb = r["description_embedding"]
        if emb is not None and not isinstance(emb, list):
            emb = [float(x) for x in str(emb).strip('[]').split(',')]
        result.append({"id": r["id"], "name": r["name"], "embedding": emb})
    return result


def best_project_match(embedding, projects, threshold=0.5):
    scored = []
    for p in projects:
        if p["embedding"]:
            sim = cosine_similarity(embedding, p["embedding"])
            scored.append((sim, p))
    scored.sort(key=lambda x: x[0], reverse=True)
    if scored and scored[0][0] > threshold:
        return scored[0][1]
    return None


def query(question: str, project_name: str = None) -> dict:
    result = {
        "answer": "",
        "project": None,
        "sources": [],
        "tasks": [],
        "events": [],
        "errors": [],
    }

    conn = psycopg2.connect(**cfg.pg_connect)
    try:
        projects = load_projects(conn)
        embedding = embed_text(cfg, question)

        project = None
        if project_name:
            project = next((p for p in projects if p["name"].lower() == project_name.lower()), None)
            if not project:
                result["errors"].append(f"Project '{project_name}' not found")
                return result
        elif embedding:
            project = best_project_match(embedding, projects, threshold=0.5)

        if not project:
            result["errors"].append("No matching project found — try specifying a project name")
            return result

        result["project"] = project["name"]
        project_id = project["id"]

        # Haystack search (best effort)
        haystack_docs = []
        try:
            docs = _haystack_search(cfg, question, top_k=5)
            for d in docs:
                meta = d.get("meta", {})
                if meta.get("rag_tag") == project["name"]:
                    content = d.get("content", "")
                    haystack_docs.append({
                        "haystack_doc_id": meta.get("haystack_doc_id"),
                        "content_snippet": content[:200],
                        "rag_tag": meta.get("rag_tag"),
                    })
        except Exception as e:
            result["errors"].append(f"Haystack unavailable: {e} — falling back to Postgres only")

        # SQL tasks
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                "SELECT id, title, status, deadline, owner_id "
                "FROM ringorag.tasks WHERE project_id = %s ORDER BY created_at DESC LIMIT 20",
                (project_id,)
            )
            result["tasks"] = [dict(r) for r in cur.fetchall()]

        # SQL events
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                "SELECT id, title, date, description "
                "FROM ringorag.events WHERE project_id = %s ORDER BY date DESC LIMIT 10",
                (project_id,)
            )
            result["events"] = [dict(r) for r in cur.fetchall()]

        result["sources"] = haystack_docs

        # Build answer
        if haystack_docs:
            result["answer"] = " | ".join(d["content_snippet"] for d in haystack_docs[:3])
        elif result["tasks"]:
            result["answer"] = (
                f"Found {len(result['tasks'])} task(s) in {project['name']}. "
                f"Latest: {result['tasks'][0]['title']}"
            )
        else:
            result["answer"] = f"No documents or tasks found for project '{project['name']}'"

    finally:
        conn.close()

    return result


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 query.py \"<question>\" [project_name]", file=sys.stderr)
        sys.exit(1)

    q = sys.argv[1]
    p = sys.argv[2] if len(sys.argv) > 2 else None

    out = query(q, p)
    print(json.dumps(out, indent=2, default=str))
