#!/usr/bin/env python3
"""
check_permission.py — Unified permission checker for RingoRAG.

Resolves sender → stakeholder, derives effective permissions from role defaults
plus explicit grants in stakeholder_permissions, and checks a specific permission code.

Usage:
    python3 check_permission.py --sender "MrGreen" --channel telegram --permission TASK_CREATE
    python3 check_permission.py --sender "MrGreen" --channel telegram --list-permissions

Returns JSON:
    {
      "allowed": true,
      "stakeholder_id": 2,
      "stakeholder": "Andrei Khrustaleu",
      "role": "admin",
      "permission": "TASK_CREATE",
      "source": "role"   // "role" | "explicit" | "denied"
    }

    --list-permissions returns:
    {
      "stakeholder_id": 2,
      "stakeholder": "Andrei Khrustaleu",
      "role": "admin",
      "role_permissions": [...],
      "explicit_permissions": [...],
      "effective_permissions": [...]
    }
"""

import sys
import json
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2

# ---------------------------------------------------------------------------
# Role → default permission codes
# ---------------------------------------------------------------------------
VIEWER_PERMS = {
    "QUERY_PROJECT",
    "QUERY_CROSS_PROJECT",
}

MEMBER_PERMS = VIEWER_PERMS | {
    "INGEST_TEXT",
    "INGEST_FILE",
    "TASK_CREATE",
    "TASK_UPDATE_STATUS",
    "TASK_UPDATE_ANY",
    "TASK_ASSIGN_OWNER",
    "EVENT_CREATE",
    "EVENT_UPDATE",
    "STAKEHOLDER_CREATE",
    "STAKEHOLDER_UPDATE",
    "STAKEHOLDER_RELATE",
    "STAKEHOLDER_UNRELATE",
    "CLASSIFY_RESOLVE",
    "CLASSIFY_RECLASSIFY",
    "NOTIFY_BRIEFING",
    "NOTIFY_ALERTS",
    "STANDUP_RECEIVE",
    "STANDUP_SUBMIT",
    "STANDUP_VIEW_SUMMARY",
    "EMAIL_INGEST",
}

ADMIN_PERMS = MEMBER_PERMS | {
    "STANDUP_FACILITATE",
    "PROJECT_CREATE",
    "PROJECT_UPDATE_DESC",
    "MAINTENANCE_RESYNTHESIZE",
    "MAINTENANCE_MERGE",
    "MAINTENANCE_ARCHIVE",
    "MAINTENANCE_AUDIT",
    "PERMISSION_CREATE",
}

ROLE_PERMISSIONS = {
    "viewer": VIEWER_PERMS,
    "member": MEMBER_PERMS,
    "admin":  ADMIN_PERMS,
}


def get_role_permissions(role: str) -> set:
    """Return the set of permission codes granted by the given role."""
    return ROLE_PERMISSIONS.get(role, VIEWER_PERMS)


def resolve_stakeholder(conn, sender: str, channel: str):
    """Resolve sender string to (stakeholder_id, name, permission_level) or None."""
    cur = conn.cursor()

    # 1. Match via stakeholder_identities (identifier or label)
    cur.execute("""
        SELECT s.id, s.name, s.permission_level
        FROM ringorag.stakeholder_identities si
        JOIN ringorag.stakeholders s ON s.id = si.stakeholder_id
        WHERE si.identifier ILIKE %s OR si.label ILIKE %s
        ORDER BY si.confidence DESC
        LIMIT 1
    """, (f"%{sender}%", f"%{sender}%"))
    row = cur.fetchone()
    if row:
        return row

    # 2. Match via stakeholders direct fields (name, telegram, notes)
    cur.execute("""
        SELECT id, name, permission_level
        FROM ringorag.stakeholders
        WHERE name ILIKE %s
           OR telegram ILIKE %s
           OR notes ILIKE %s
        LIMIT 1
    """, (f"%{sender}%", f"%{sender}%", f"%{sender}%"))
    return cur.fetchone()


def load_explicit_permissions(conn, stakeholder_id: int) -> set:
    """Load explicitly granted permission codes from stakeholder_permissions."""
    cur = conn.cursor()
    cur.execute("""
        SELECT p.code
        FROM ringorag.stakeholder_permissions sp
        JOIN ringorag.permissions p ON p.id = sp.permission_id
        WHERE sp.stakeholder_id = %s
    """, (stakeholder_id,))
    return {row[0] for row in cur.fetchall()}


def main():
    parser = argparse.ArgumentParser(
        description="Check or list permissions for a sender."
    )
    parser.add_argument("--sender", required=True, help="Sender identifier")
    parser.add_argument("--channel", default="unknown", help="Channel (telegram, email, etc.)")
    parser.add_argument("--permission", help="Permission code to check (e.g. TASK_CREATE)")
    parser.add_argument("--list-permissions", action="store_true",
                        help="List all effective permissions instead of checking one")
    args = parser.parse_args()

    if not args.permission and not args.list_permissions:
        parser.error("Either --permission or --list-permissions is required.")

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        row = resolve_stakeholder(conn, args.sender, args.channel)

        if row:
            stakeholder_id, stakeholder_name, role = row
            role = role or "viewer"
            explicit_perms = load_explicit_permissions(conn, stakeholder_id)
        else:
            stakeholder_id = None
            stakeholder_name = None
            role = "viewer"
            explicit_perms = set()

        conn.close()
    except Exception as e:
        print(json.dumps({
            "allowed": False,
            "stakeholder": None,
            "role": "viewer",
            "message": f"DB error during permission check: {e}"
        }))
        sys.exit(1)

    role_perms = get_role_permissions(role)
    effective_perms = role_perms | explicit_perms

    # --list-permissions mode
    if args.list_permissions:
        print(json.dumps({
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "role": role,
            "role_permissions": sorted(role_perms),
            "explicit_permissions": sorted(explicit_perms),
            "effective_permissions": sorted(effective_perms),
        }, indent=2))
        return

    # --permission check mode
    permission = args.permission.upper()

    # Unknown permission code — load all known codes from DB to validate
    try:
        conn2 = psycopg2.connect(**cfg.pg_connect)
        cur2 = conn2.cursor()
        cur2.execute("SELECT code FROM ringorag.permissions")
        known_codes = {r[0] for r in cur2.fetchall()}
        conn2.close()
    except Exception:
        known_codes = set()

    if permission not in known_codes:
        print(json.dumps({
            "allowed": False,
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "role": role,
            "permission": permission,
            "source": "denied",
            "message": (
                f"Unknown permission code '{permission}'. "
                "Not found in ringorag.permissions table."
            )
        }))
        sys.exit(1)

    if stakeholder_id is None:
        print(json.dumps({
            "allowed": False,
            "stakeholder_id": None,
            "stakeholder": None,
            "role": "viewer",
            "permission": permission,
            "source": "denied",
            "message": f"Sender '{args.sender}' not found. Access denied."
        }))
        sys.exit(1)

    if permission in effective_perms:
        source = "role" if permission in role_perms else "explicit"
        print(json.dumps({
            "allowed": True,
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "role": role,
            "permission": permission,
            "source": source,
        }))
    else:
        print(json.dumps({
            "allowed": False,
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "role": role,
            "permission": permission,
            "source": "denied",
            "message": (
                f"Permission denied: '{permission}' not in effective permissions for "
                f"'{stakeholder_name}' (role={role})."
            )
        }))
        sys.exit(1)


if __name__ == "__main__":
    main()
