#!/usr/bin/env python3
"""
resolve_classification.py — Resolve a pending classification row by ingesting into a named project.

Usage:
    python3 resolve_classification.py --id <N> --project "ProjectName" [--user-explanation "extra context"]

Output: JSON with resolution result.
"""

import sys
import json
import argparse
import subprocess as _sp
import requests

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2
import psycopg2.extras
import ingest as ingest_module

OLLAMA_EMBED_URL = "http://172.17.0.2:11434/api/embed"
OLLAMA_EMBED_MODEL = "nomic-embed-text:latest"


def embed_text_ollama(text: str) -> list:
    resp = requests.post(
        OLLAMA_EMBED_URL,
        json={"model": OLLAMA_EMBED_MODEL, "input": text},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    # Ollama returns {"embeddings": [[...]]} for newer versions or {"embedding": [...]}
    if "embeddings" in data:
        return data["embeddings"][0]
    return data["embedding"]


def load_pending(conn, pending_id: int) -> dict:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT id, raw_text, source_channel
            FROM ringorag.pending_classification
            WHERE id = %s AND status = 'pending'
        """, (pending_id,))
        row = cur.fetchone()
    if not row:
        raise ValueError(f"No pending classification row with id={pending_id} and status='pending'")
    return dict(row)


def find_project(conn, project_name: str) -> dict:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        # Exact match first
        cur.execute("SELECT id, name, description FROM ringorag.rag_projects WHERE LOWER(name) = LOWER(%s)", (project_name,))
        row = cur.fetchone()
        if row:
            return dict(row)
        # LIKE fallback
        cur.execute("SELECT id, name, description FROM ringorag.rag_projects WHERE LOWER(name) LIKE LOWER(%s) LIMIT 1", (f"%{project_name}%",))
        row = cur.fetchone()
        if row:
            return dict(row)
    raise ValueError(f"Project '{project_name}' not found in ringorag.rag_projects")


def mark_resolved(conn, pending_id: int, project_id: int):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE ringorag.pending_classification SET status='resolved', resolved_project_id=%s WHERE id=%s",
            (project_id, pending_id),
        )


def update_project_description(conn, project_id: int, project: dict, explanation: str):
    old_desc = project.get("description") or ""
    new_desc = old_desc.rstrip() + "\n\n" + explanation if old_desc else explanation

    embedding = embed_text_ollama(new_desc)
    emb_str = '[' + ','.join(str(x) for x in embedding) + ']'

    with conn.cursor() as cur:
        cur.execute(
            "UPDATE ringorag.rag_projects SET description=%s, description_embedding=%s::vector WHERE id=%s",
            (new_desc, emb_str, project_id),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", type=int, required=True, help="pending_classification row id")
    parser.add_argument("--project", required=True, help="Project name to assign to")
    parser.add_argument("--user-explanation", default=None, help="Extra context to append to project description")
    parser.add_argument("--sender", default="unknown", help="Sender requesting resolution (for permission check)")
    args = parser.parse_args()

    _perm = json.loads(_sp.run(
        [sys.executable, '/home/andrei/.openclaw/workspace/ringorag/check_permission.py',
         '--sender', args.sender, '--channel', getattr(args, 'channel', 'unknown'),
         '--operation', 'resolve_classification'],
        capture_output=True, text=True
    ).stdout)
    if not _perm.get('allowed'):
        print(json.dumps({"status": "error", "message": _perm.get('message', 'Permission denied')}))
        sys.exit(1)

    result = {
        "status": "ok",
        "pending_id": args.id,
        "project": args.project,
        "tasks_inserted": [],
    }

    conn = psycopg2.connect(**cfg.pg_connect)
    conn.autocommit = False
    try:
        pending = load_pending(conn, args.id)
        project = find_project(conn, args.project)

        # Run ingest on the raw text into the resolved project
        ingest_result = ingest_module.ingest(pending["raw_text"], project["name"])
        result["tasks_inserted"] = ingest_result.get("tasks_inserted", [])
        if ingest_result.get("errors"):
            result["ingest_errors"] = ingest_result["errors"]

        # Mark pending row as resolved
        mark_resolved(conn, args.id, project["id"])

        # Optionally extend project description
        if args.user_explanation:
            update_project_description(conn, project["id"], project, args.user_explanation)
            result["description_updated"] = True

        conn.commit()

    except Exception as e:
        conn.rollback()
        result["status"] = "error"
        result["error"] = str(e)
    finally:
        conn.close()

    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
