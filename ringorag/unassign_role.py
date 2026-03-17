#!/usr/bin/env python3
"""
unassign_role.py — Remove a stakeholder's assignment from a project.

Usage:
    python3 unassign_role.py --stakeholder "Elo" --project "PvF TV service"
"""

import sys
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2


def main():
    parser = argparse.ArgumentParser(description="Unassign a stakeholder from a project.")
    parser.add_argument("--stakeholder", required=True)
    parser.add_argument("--project", required=True)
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
            SELECT id, name FROM ringorag.rag_projects
            WHERE name ILIKE %s LIMIT 1
        """, (f"%{args.project}%",))
        prow = cur.fetchone()
        if not prow:
            print(f"❌ Project '{args.project}' not found.")
            conn.close()
            sys.exit(1)
        pid, pname = prow

        cur.execute("""
            DELETE FROM ringorag.stakeholder_projects
            WHERE stakeholder_id = %s AND project_id = %s
        """, (sid, pid))
        if cur.rowcount == 0:
            print(f"ℹ️  {sname} was not assigned to {pname}.")
        else:
            conn.commit()
            print(f"✅ {sname} unassigned from {pname}")
        conn.close()

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
