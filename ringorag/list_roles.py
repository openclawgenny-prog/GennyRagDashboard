#!/usr/bin/env python3
"""
list_roles.py — List stakeholder roles and project assignments.

Usage:
    python3 list_roles.py                              # all stakeholders summary
    python3 list_roles.py --stakeholder "Elo"          # role + all assigned projects
    python3 list_roles.py --project "PvF TV service"   # all with access to project
    python3 list_roles.py --list-roles                 # show roles table
"""

import sys
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2


def main():
    parser = argparse.ArgumentParser(description="List stakeholder roles and project assignments.")
    parser.add_argument("--stakeholder", help="Filter by stakeholder name (ILIKE)")
    parser.add_argument("--project", help="Filter by project name (ILIKE)")
    parser.add_argument("--list-roles", action="store_true", help="Show the roles table")
    args = parser.parse_args()

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        cur = conn.cursor()

        if args.list_roles:
            cur.execute("SELECT id, name, description FROM ringorag.roles ORDER BY id")
            rows = cur.fetchall()
            print(f"{'ID':<4} {'Name':<10} Description")
            print("-" * 70)
            for rid, rname, rdesc in rows:
                print(f"{rid:<4} {rname:<10} {rdesc or ''}")
            conn.close()
            return

        if args.project:
            # Show all stakeholders with access to this project (explicit + implicit admins)
            cur.execute("""
                SELECT project_id, project_name, stakeholder_id, stakeholder_name, role, assignment
                FROM ringorag.v_project_access
                WHERE project_name ILIKE %s
                ORDER BY stakeholder_name
            """, (f"%{args.project}%",))
            rows = cur.fetchall()
            if not rows:
                print(f"No access found for project matching '{args.project}'.")
                conn.close()
                return
            project_name = rows[0][1]
            print(f"Access to project: {project_name}\n")
            print(f"{'ID':<4} {'Stakeholder':<30} {'Role':<10} {'Assignment'}")
            print("-" * 60)
            for _, pname, sid, sname, role, assignment in rows:
                print(f"{sid:<4} {sname:<30} {role:<10} {assignment}")

        elif args.stakeholder:
            # Show one stakeholder's global role + all assigned projects
            cur.execute("""
                SELECT s.id, s.name, COALESCE(r.name, 'member') AS global_role
                FROM ringorag.stakeholders s
                LEFT JOIN ringorag.roles r ON r.id = s.permission_role_id
                WHERE s.name ILIKE %s LIMIT 1
            """, (f"%{args.stakeholder}%",))
            row = cur.fetchone()
            if not row:
                print(f"❌ Stakeholder '{args.stakeholder}' not found.")
                conn.close()
                sys.exit(1)
            sid, sname, global_role = row
            print(f"Stakeholder: {sname}  (id={sid})  global_role={global_role}\n")

            cur.execute("""
                SELECT project_id, project_name, project_role
                FROM ringorag.v_stakeholder_projects
                WHERE stakeholder_id = %s
                ORDER BY project_name
            """, (sid,))
            projects = cur.fetchall()
            if not projects:
                print("No project assignments.")
            else:
                print(f"{'Project ID':<12} {'Project':<40} {'Role'}")
                print("-" * 65)
                for pid, pname, prole in projects:
                    print(f"{pid:<12} {pname:<40} {prole}")

        else:
            # All stakeholders summary
            cur.execute("""
                SELECT stakeholder_id, name, global_role, assigned_project_count, has_implicit_access
                FROM ringorag.v_stakeholder_roles
                ORDER BY name
            """)
            rows = cur.fetchall()
            print(f"{'ID':<4} {'Name':<30} {'Global Role':<12} {'Projects':<10} {'Implicit Access'}")
            print("-" * 70)
            for sid, name, role, count, implicit in rows:
                implicit_str = "yes (admin)" if implicit else "no"
                print(f"{sid:<4} {name:<30} {role or 'member':<12} {count:<10} {implicit_str}")

        conn.close()

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
