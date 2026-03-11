#!/usr/bin/env python3
"""
list_permissions.py — List stakeholder permissions (role defaults + explicit grants).

Usage:
    python3 list_permissions.py                          # all stakeholders summary
    python3 list_permissions.py --stakeholder "Elo"     # full effective perms for one person
    python3 list_permissions.py --role member            # what member role grants
    python3 list_permissions.py --stakeholder "Elo" --json  # JSON output
"""

import sys
import json
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2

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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stakeholder", help="Show full effective permissions for this person")
    parser.add_argument("--role", choices=["viewer", "member", "admin"],
                        help="Show default permissions for this role")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Output as JSON")
    args = parser.parse_args()

    # --role mode: no DB needed
    if args.role and not args.stakeholder:
        perms = sorted(ROLE_PERMISSIONS[args.role])
        if args.as_json:
            print(json.dumps({"role": args.role, "permissions": perms}, indent=2))
        else:
            print(f"Role '{args.role}' grants {len(perms)} permissions:")
            for p in perms:
                print(f"  {p}")
        return

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        cur = conn.cursor()

        if args.stakeholder:
            # Single stakeholder detail
            cur.execute("""
                SELECT id, name, permission_level FROM ringorag.stakeholders
                WHERE name ILIKE %s LIMIT 1
            """, (f"%{args.stakeholder}%",))
            row = cur.fetchone()
            if not row:
                print(f"❌ Stakeholder '{args.stakeholder}' not found.")
                sys.exit(1)
            sid, sname, role = row
            role = role or "viewer"

            cur.execute("""
                SELECT p.code FROM ringorag.stakeholder_permissions sp
                JOIN ringorag.permissions p ON p.id = sp.permission_id
                WHERE sp.stakeholder_id = %s
            """, (sid,))
            explicit = {r[0] for r in cur.fetchall()}
            role_perms = ROLE_PERMISSIONS.get(role, VIEWER_PERMS)
            effective = role_perms | explicit

            if args.as_json:
                print(json.dumps({
                    "stakeholder_id": sid,
                    "stakeholder": sname,
                    "role": role,
                    "role_permissions": sorted(role_perms),
                    "explicit_permissions": sorted(explicit),
                    "effective_permissions": sorted(effective),
                }, indent=2))
            else:
                print(f"Stakeholder: {sname}  (id={sid}, role={role})")
                print(f"\nRole permissions ({len(role_perms)}):")
                for p in sorted(role_perms):
                    marker = "  " if p not in explicit else "* "
                    print(f"  {marker}{p}")
                if explicit:
                    print(f"\nExplicit grants ({len(explicit)}):")
                    for p in sorted(explicit):
                        print(f"  + {p}")
                print(f"\nTotal effective: {len(effective)} permissions")

        else:
            # All stakeholders summary
            cur.execute("""
                SELECT s.id, s.name, s.permission_level,
                       COUNT(sp.permission_id) as explicit_count
                FROM ringorag.stakeholders s
                LEFT JOIN ringorag.stakeholder_permissions sp ON sp.stakeholder_id = s.id
                GROUP BY s.id, s.name, s.permission_level
                ORDER BY s.id
            """)
            rows = cur.fetchall()

            if args.as_json:
                out = []
                for sid, sname, role, ecount in rows:
                    role = role or "viewer"
                    rperms = ROLE_PERMISSIONS.get(role, VIEWER_PERMS)
                    out.append({
                        "stakeholder_id": sid,
                        "stakeholder": sname,
                        "role": role,
                        "role_permission_count": len(rperms),
                        "explicit_grant_count": ecount,
                        "effective_permission_count": len(rperms) + ecount,
                    })
                print(json.dumps(out, indent=2))
            else:
                print(f"{'ID':<4} {'Name':<30} {'Role':<8} {'Role Perms':<12} {'Explicit':<10} {'Total'}")
                print("-" * 75)
                for sid, sname, role, ecount in rows:
                    role = role or "viewer"
                    rperms = ROLE_PERMISSIONS.get(role, VIEWER_PERMS)
                    total = len(rperms | set())  # explicit could overlap but for display this is fine
                    print(f"{sid:<4} {sname:<30} {role:<8} {len(rperms):<12} {ecount:<10} {len(rperms) + ecount}")

        conn.close()

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
