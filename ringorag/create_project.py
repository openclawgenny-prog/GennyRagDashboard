#!/usr/bin/env python3
"""
create_project.py — Create a new project in ringorag.rag_projects.

Usage:
    python3 create_project.py \
        --name "Realestate voice agent" \
        --description "A Pilot voice agent with integration to realestate database."

Returns JSON:
    {"status": "ok", "id": N, "name": "...", "description": "..."}
On error:
    {"status": "error", "message": "..."}
"""

import sys
import json
import argparse
import subprocess as _sp
from datetime import datetime

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2
from utils import embed_text

import pytz
AMS = pytz.timezone("Europe/Amsterdam")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True, help="Project name")
    parser.add_argument("--description", default="", help="Project description")
    parser.add_argument("--sender", default="unknown", help="Sender requesting creation (for permission check)")
    args = parser.parse_args()

    _perm = json.loads(_sp.run(
        [sys.executable, '/home/andrei/.openclaw/workspace/ringorag/check_permission.py',
         '--sender', args.sender, '--channel', getattr(args, 'channel', 'unknown'),
         '--operation', 'create_project'],
        capture_output=True, text=True
    ).stdout)
    if not _perm.get('allowed'):
        print(json.dumps({"status": "error", "message": _perm.get('message', 'Permission denied')}))
        sys.exit(1)

    name = args.name.strip()
    description = args.description.strip()

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
    except Exception as e:
        print(json.dumps({"status": "error", "message": f"DB connection failed: {e}"}))
        sys.exit(1)

    try:
        with conn.cursor() as cur:
            # Check for existing project
            cur.execute("SELECT id, name FROM ringorag.rag_projects WHERE LOWER(name) = LOWER(%s) LIMIT 1", (name,))
            existing = cur.fetchone()
            if existing:
                print(json.dumps({"status": "error", "message": f"Project already exists with id={existing[0]}: {existing[1]}"}))
                conn.close()
                sys.exit(1)

        # Embed description
        embedding = embed_text(cfg, description) if description else None
        if description and embedding is None:
            print(json.dumps({"status": "error", "message": "Failed to generate embedding for description"}))
            conn.close()
            sys.exit(1)

        # Check domains column type
        with conn.cursor() as cur:
            cur.execute("""
                SELECT data_type FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'rag_projects' AND column_name = 'domains'
            """)
            row = cur.fetchone()
            domains_type = row[0] if row else None

        now = datetime.now(AMS)

        with conn.cursor() as cur:
            if embedding is not None:
                embedding_str = "[" + ",".join(str(x) for x in embedding) + "]"
                cur.execute(
                    "INSERT INTO ringorag.rag_projects (name, description, description_embedding, created) "
                    "VALUES (%s, %s, %s::vector, %s) RETURNING id",
                    (name, description, embedding_str, now)
                )
            else:
                cur.execute(
                    "INSERT INTO ringorag.rag_projects (name, description, created) "
                    "VALUES (%s, %s, %s) RETURNING id",
                    (name, description, now)
                )
            new_id = cur.fetchone()[0]
        conn.commit()

    except Exception as e:
        conn.rollback()
        print(json.dumps({"status": "error", "message": str(e)}))
        conn.close()
        sys.exit(1)
    finally:
        conn.close()

    print(json.dumps({"status": "ok", "id": new_id, "name": name, "description": description}))


if __name__ == "__main__":
    main()
