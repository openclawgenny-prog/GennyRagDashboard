#!/usr/bin/env python3
"""
check_permission.py — Role-based permission checker for RingoRAG.

Usage:
    python3 check_permission.py --sender "MrGreen" --channel telegram --project "PvF TV service"
    python3 check_permission.py --sender "MrGreen" --channel telegram --list-projects

Returns JSON:
    {
      "allowed": true,
      "stakeholder_id": 2,
      "stakeholder": "Andrei Khrustaleu",
      "global_role": "admin",
      "project_role": "admin",
      "assignment": "implicit",
      "project": "PvF TV service"
    }
"""

import sys
import json
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2


def resolve_stakeholder(conn, sender: str):
    """Resolve sender string to (stakeholder_id, name, global_role_name) or None."""
    cur = conn.cursor()

    # 1. Try name match
    cur.execute("""
        SELECT s.id, s.name, COALESCE(r.name, 'member') AS global_role
        FROM ringorag.stakeholders s
        LEFT JOIN ringorag.roles r ON r.id = s.permission_role_id
        WHERE s.name ILIKE %s
        LIMIT 1
    """, (f"%{sender}%",))
    row = cur.fetchone()
    if row:
        return row

    # 2. Match via stakeholder_identities
    cur.execute("""
        SELECT s.id, s.name, COALESCE(r.name, 'member') AS global_role
        FROM ringorag.stakeholder_identities si
        JOIN ringorag.stakeholders s ON s.id = si.stakeholder_id
        LEFT JOIN ringorag.roles r ON r.id = s.permission_role_id
        WHERE si.identifier ILIKE %s OR si.label ILIKE %s
        ORDER BY si.confidence DESC
        LIMIT 1
    """, (f"%{sender}%", f"%{sender}%"))
    row = cur.fetchone()
    if row:
        return row

    # 3. Fallback: search via stakeholder_identities
    cur.execute("""
        SELECT s.id, s.name, COALESCE(r.name, 'member') AS global_role
        FROM ringorag.stakeholders s
        LEFT JOIN ringorag.roles r ON r.id = s.permission_role_id
        WHERE EXISTS (
          SELECT 1 FROM ringorag.stakeholder_identities si
          WHERE si.stakeholder_id = s.id AND si.identifier ILIKE %s
        )
        OR s.name ILIKE %s
        LIMIT 1
    """, (f"%{sender}%", f"%{sender}%"))
    return cur.fetchone()


def resolve_project(conn, project_name: str):
    """Resolve project name to (project_id, project_name) or None."""
    cur = conn.cursor()
    cur.execute("""
        SELECT id, name FROM public.rag_projects
        WHERE name ILIKE %s LIMIT 1
    """, (f"%{project_name}%",))
    return cur.fetchone()


def get_project_assignment(conn, stakeholder_id: int, project_id: int):
    """Return role name for this stakeholder+project, or None."""
    cur = conn.cursor()
    cur.execute("""
        SELECT r.name
        FROM ringorag.stakeholder_projects sp
        JOIN ringorag.roles r ON r.id = sp.role_id
        WHERE sp.stakeholder_id = %s AND sp.project_id = %s
        LIMIT 1
    """, (stakeholder_id, project_id))
    row = cur.fetchone()
    return row[0] if row else None


def list_accessible_projects(conn, stakeholder_id: int, global_role: str):
    """Return list of {project_id, project_name, project_role, assignment}."""
    cur = conn.cursor()
    if global_role == 'admin':
        cur.execute("SELECT id, name FROM public.rag_projects ORDER BY name")
        return [
            {"project_id": r[0], "project_name": r[1],
             "project_role": "admin", "assignment": "implicit"}
            for r in cur.fetchall()
        ]
    cur.execute("""
        SELECT rp.id, rp.name, r.name AS role
        FROM ringorag.stakeholder_projects sp
        JOIN public.rag_projects rp ON rp.id = sp.project_id
        JOIN ringorag.roles r ON r.id = sp.role_id
        WHERE sp.stakeholder_id = %s
        ORDER BY rp.name
    """, (stakeholder_id,))
    return [
        {"project_id": r[0], "project_name": r[1],
         "project_role": r[2], "assignment": "explicit"}
        for r in cur.fetchall()
    ]


def main():
    parser = argparse.ArgumentParser(description="Check role-based access for a sender.")
    parser.add_argument("--sender", required=True)
    parser.add_argument("--channel", default="unknown")
    parser.add_argument("--project", help="Project name to check access for")
    parser.add_argument("--list-projects", action="store_true",
                        help="List all projects this sender can access")
    args = parser.parse_args()

    if not args.project and not args.list_projects:
        parser.error("Either --project or --list-projects is required.")

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        row = resolve_stakeholder(conn, args.sender)
    except Exception as e:
        print(json.dumps({"allowed": False, "message": f"DB error: {e}"}))
        sys.exit(1)

    if not row:
        print(json.dumps({
            "allowed": False,
            "stakeholder": None,
            "global_role": None,
            "message": f"Sender '{args.sender}' not found."
        }))
        sys.exit(1)

    stakeholder_id, stakeholder_name, global_role = row

    # --list-projects mode
    if args.list_projects:
        projects = list_accessible_projects(conn, stakeholder_id, global_role)
        conn.close()
        print(json.dumps({
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "global_role": global_role,
            "projects": projects,
        }, indent=2))
        return

    # --project check mode
    project_row = resolve_project(conn, args.project)
    if not project_row:
        conn.close()
        print(json.dumps({
            "allowed": False,
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "global_role": global_role,
            "message": f"Project '{args.project}' not found."
        }))
        sys.exit(1)

    project_id, project_name = project_row

    if global_role == "admin":
        conn.close()
        print(json.dumps({
            "allowed": True,
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "global_role": global_role,
            "project_role": "admin",
            "assignment": "implicit",
            "project": project_name,
        }, indent=2))
        return

    # Non-admin: check explicit assignment
    project_role = get_project_assignment(conn, stakeholder_id, project_id)
    conn.close()

    if project_role:
        print(json.dumps({
            "allowed": True,
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "global_role": global_role,
            "project_role": project_role,
            "assignment": "explicit",
            "project": project_name,
        }, indent=2))
    else:
        print(json.dumps({
            "allowed": False,
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "global_role": global_role,
            "project_role": None,
            "assignment": None,
            "project": project_name,
            "message": f"'{stakeholder_name}' is not assigned to project '{project_name}'.",
        }, indent=2))
        sys.exit(1)


if __name__ == "__main__":
    main()
