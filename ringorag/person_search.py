"""
person_search.py — Search stakeholders by semantic name query.

Usage:
    python3 person_search.py --query "Elo" [--project "PvF TV service"]
"""

import argparse
import json
import psycopg2
from config import cfg
from utils import embed_text, cosine_similarity


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True, help="Name or partial name to search")
    parser.add_argument("--project", help="Filter to stakeholders linked to this project")
    args = parser.parse_args()

    conn = psycopg2.connect(**cfg.pg_connect)
    results = []

    try:
        # Try semantic search
        query_vec = embed_text(cfg, args.query)

        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, role, name_embedding::text FROM ringorag.stakeholders"
            )
            rows = cur.fetchall()

        if query_vec:
            scored = []
            for (sid, name, role, emb_str) in rows:
                if emb_str:
                    vec = json.loads(emb_str)
                    sim = cosine_similarity(query_vec, vec)
                    if sim >= 0.4:
                        scored.append((sid, name, role, sim))
            scored.sort(key=lambda x: x[3], reverse=True)
        else:
            # ILIKE fallback
            scored = [(sid, name, role, 0.0) for (sid, name, role, _) in rows
                      if args.query.lower() in (name or "").lower()]

        for (sid, name, role, sim) in scored:
            # Load projects
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT p.name FROM ringorag.stakeholder_projects sp
                    JOIN ringorag.rag_projects p ON p.id = sp.project_id
                    WHERE sp.stakeholder_id = %s
                """, (sid,))
                projects = [r[0] for r in cur.fetchall()]

            # Filter by project if requested
            if args.project and args.project not in projects:
                continue

            # Load contacts from inline fields
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT email, telegram, phone FROM ringorag.stakeholders
                    WHERE id = %s
                """, (sid,))
                row = cur.fetchone()
                contacts = []
                if row:
                    if row[0]: contacts.append({"channel": "email", "identifier": row[0]})
                    if row[1]: contacts.append({"channel": "telegram", "identifier": row[1]})
                    if row[2]: contacts.append({"channel": "phone", "identifier": row[2]})

            results.append({
                "id": sid,
                "name": name,
                "role": role,
                "similarity": round(sim, 4),
                "projects": projects,
                "contacts": contacts,
            })

    finally:
        conn.close()

    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
