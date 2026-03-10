#!/usr/bin/env python3
"""
check_permission.py — Resolve sender → stakeholder and check operation permission.

Usage:
    python3 check_permission.py --sender "MrGreen" --channel telegram --operation delete_project

Returns JSON:
    {"allowed": true, "stakeholder_id": 2, "stakeholder": "Andrei Khrustaleu", "level": "admin", "operation": "delete_project"}
    {"allowed": false, "stakeholder": null, "level": "viewer", "operation": "delete_project",
     "message": "Permission denied: operation 'delete_project' requires admin, sender 'xyz' has viewer access."}
"""

import sys
import json
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2

PERMISSION_MAP = {
    # Admin only
    "delete_project":          "admin",
    "create_project":          "admin",
    "resolve_classification":  "admin",
    "run_standup":             "admin",
    "archive_project":         "admin",
    # Member+
    "delete_task":             "member",
    "store_action_point":      "member",
    "set_project_deadline":    "member",
    "create_task":             "member",
    "ingest":                  "member",
    # Viewer+
    "query":                   "viewer",
    "lookahead":               "viewer",
    "list_projects":           "viewer",
}

LEVEL_RANK = {"viewer": 0, "member": 1, "admin": 2}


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
    row = cur.fetchone()
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sender", required=True, help="Sender identifier")
    parser.add_argument("--channel", default="unknown", help="Channel (telegram, email, etc.)")
    parser.add_argument("--operation", required=True, help="Operation to check")
    args = parser.parse_args()

    operation = args.operation
    sender = args.sender

    # Unknown operation
    if operation not in PERMISSION_MAP:
        print(json.dumps({
            "allowed": False,
            "stakeholder": None,
            "level": "viewer",
            "operation": operation,
            "message": f"Unknown operation '{operation}'. Not in PERMISSION_MAP."
        }))
        sys.exit(1)

    required_level = PERMISSION_MAP[operation]

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        row = resolve_stakeholder(conn, sender, args.channel)
        conn.close()
    except Exception as e:
        print(json.dumps({
            "allowed": False,
            "stakeholder": None,
            "level": "viewer",
            "operation": operation,
            "message": f"DB error during permission check: {e}"
        }))
        sys.exit(1)

    if row:
        stakeholder_id, stakeholder_name, level = row
    else:
        stakeholder_id = None
        stakeholder_name = None
        level = "viewer"

    allowed = LEVEL_RANK.get(level, 0) >= LEVEL_RANK[required_level]

    if allowed:
        print(json.dumps({
            "allowed": True,
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "level": level,
            "operation": operation
        }))
    else:
        print(json.dumps({
            "allowed": False,
            "stakeholder_id": stakeholder_id,
            "stakeholder": stakeholder_name,
            "level": level,
            "operation": operation,
            "message": (
                f"Permission denied: operation '{operation}' requires {required_level}, "
                f"sender '{sender}' has {level} access."
            )
        }))
        sys.exit(1)


if __name__ == "__main__":
    main()
