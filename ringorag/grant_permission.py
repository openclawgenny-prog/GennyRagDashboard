#!/usr/bin/env python3
"""
grant_permission.py — Grant an explicit permission to a stakeholder.

Usage:
    python3 grant_permission.py --stakeholder "Elo" --permission TASK_CREATE [--granted-by "Andrei"]
"""

import sys
import json
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2


def resolve_stakeholder_by_name(conn, name: str):
    """Resolve stakeholder by name using ILIKE."""
    cur = conn.cursor()
    cur.execute("""
        SELECT id, name FROM ringorag.stakeholders
        WHERE name ILIKE %s
        LIMIT 1
    """, (f"%{name}%",))
    return cur.fetchone()


def main():
    parser = argparse.ArgumentParser(description="Grant a permission to a stakeholder.")
    parser.add_argument("--stakeholder", required=True, help="Stakeholder name")
    parser.add_argument("--permission", required=True, help="Permission code (e.g. TASK_CREATE)")
    parser.add_argument("--granted-by", default=None, help="Who is granting (for audit trail)")
    args = parser.parse_args()

    permission = args.permission.upper()

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        cur = conn.cursor()

        # Resolve stakeholder
        row = resolve_stakeholder_by_name(conn, args.stakeholder)
        if not row:
            print(f"❌ Stakeholder '{args.stakeholder}' not found.")
            sys.exit(1)
        stakeholder_id, stakeholder_name = row

        # Validate permission code
        cur.execute("SELECT id FROM ringorag.permissions WHERE code = %s", (permission,))
        perm_row = cur.fetchone()
        if not perm_row:
            print(f"❌ Permission code '{permission}' not found in ringorag.permissions.")
            sys.exit(1)
        permission_id = perm_row[0]

        # Grant (INSERT ON CONFLICT DO NOTHING)
        cur.execute("""
            INSERT INTO ringorag.stakeholder_permissions (stakeholder_id, permission_id)
            VALUES (%s, %s)
            ON CONFLICT DO NOTHING
        """, (stakeholder_id, permission_id))
        conn.commit()
        conn.close()

        print(f"✅ Granted {permission} to {stakeholder_name}")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
