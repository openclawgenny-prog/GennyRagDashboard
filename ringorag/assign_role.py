#!/usr/bin/env python3
"""
assign_role.py — Assign a role to a stakeholder on a project.

Usage:
    python3 assign_role.py --stakeholder "Elo" --project "PvF TV service" --role member
"""

import sys
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2

VALID_ROLES = ("admin", "member", "viewer", "client")


def main():
    parser = argparse.ArgumentParser(description="Assign a role to a stakeholder on a project.")
    parser.add_argument("--stakeholder", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--role", required=True, choices=VALID_ROLES)
    args = parser.parse_args()

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        cur = conn.cursor()

        # Resolve stakeholder
        cur.execute("""
            SELECT id, name FROM ringorag.stakeholders
            WHERE name ILIKE %s LIMIT 1
        """, (f"%{args.stakeholder}%",))
        srow = cur.fetchone()
        if not srow:
            print(f"❌ Stakeholder '{args.stakeholder}' not found.")
            conn.close()
            sys.exit(1)
        sid, sname = srow

        # Resolve project
        cur.execute("""
            SELECT id, name FROM public.rag_projects
            WHERE name ILIKE %s LIMIT 1
        """, (f"%{args.project}%",))
        prow = cur.fetchone()
        if not prow:
            print(f"❌ Project '{args.project}' not found.")
            conn.close()
            sys.exit(1)
        pid, pname = prow

        # UPSERT
        cur.execute("""
            INSERT INTO ringorag.stakeholder_projects (stakeholder_id, project_id, relationship)
            VALUES (%s, %s, %s)
            ON CONFLICT (stakeholder_id, project_id)
            DO UPDATE SET relationship = EXCLUDED.relationship
        """, (sid, pid, args.role))
        conn.commit()
        print(f"✅ {sname} assigned as {args.role} on {pname}")
        conn.close()

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
