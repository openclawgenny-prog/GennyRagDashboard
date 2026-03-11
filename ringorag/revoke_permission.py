#!/usr/bin/env python3
"""
revoke_permission.py — Revoke an explicit permission from a stakeholder.

Usage:
    python3 revoke_permission.py --stakeholder "Elo" --permission TASK_CREATE
"""

import sys
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2


def resolve_stakeholder_by_name(conn, name: str):
    cur = conn.cursor()
    cur.execute("""
        SELECT id, name FROM ringorag.stakeholders
        WHERE name ILIKE %s
        LIMIT 1
    """, (f"%{name}%",))
    return cur.fetchone()


def main():
    parser = argparse.ArgumentParser(description="Revoke a permission from a stakeholder.")
    parser.add_argument("--stakeholder", required=True, help="Stakeholder name")
    parser.add_argument("--permission", required=True, help="Permission code (e.g. TASK_CREATE)")
    args = parser.parse_args()

    permission = args.permission.upper()

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        cur = conn.cursor()

        row = resolve_stakeholder_by_name(conn, args.stakeholder)
        if not row:
            print(f"❌ Stakeholder '{args.stakeholder}' not found.")
            sys.exit(1)
        stakeholder_id, stakeholder_name = row

        cur.execute("SELECT id FROM ringorag.permissions WHERE code = %s", (permission,))
        perm_row = cur.fetchone()
        if not perm_row:
            print(f"❌ Permission code '{permission}' not found in ringorag.permissions.")
            sys.exit(1)
        permission_id = perm_row[0]

        cur.execute("""
            DELETE FROM ringorag.stakeholder_permissions
            WHERE stakeholder_id = %s AND permission_id = %s
        """, (stakeholder_id, permission_id))
        deleted = cur.rowcount
        conn.commit()
        conn.close()

        if deleted > 0:
            print(f"✅ Revoked {permission} from {stakeholder_name}")
        else:
            print(f"ℹ️  {stakeholder_name} did not have explicit grant for {permission} (no change).")

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
