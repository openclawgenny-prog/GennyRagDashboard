#!/usr/bin/env python3
"""
delete_project.py — Safely delete a project and re-home all its data to ToBeClassified.

Permission check: only authorised senders (defined in ALLOWED_SENDERS) may delete projects.
Protected projects (ToBeClassified) cannot be deleted.

Usage:
    python3 delete_project.py --name "t1" --sender "MrGreen"

Returns JSON:
    {"status": "ok", "deleted_project": "t1", "moved": {"tasks": N, "events": N, ...}}
    {"status": "error", "message": "..."}
"""

import sys
import json
import argparse
import subprocess as _sp

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2

# Projects that can never be deleted
PROTECTED_PROJECTS = {"tobeclassified"}


def find_project(cur, name: str):
    """Find project by exact name then LIKE. Returns (id, name) or None."""
    cur.execute("SELECT id, name FROM ringorag.rag_projects WHERE name = %s", (name,))
    row = cur.fetchone()
    if row:
        return row
    cur.execute("SELECT id, name FROM ringorag.rag_projects WHERE name ILIKE %s", (f"%{name}%",))
    row = cur.fetchone()
    return row


def find_tobeclassified(cur):
    cur.execute("SELECT id FROM ringorag.rag_projects WHERE name = 'ToBeClassified'")
    row = cur.fetchone()
    if not row:
        raise RuntimeError("ToBeClassified project not found in DB")
    return row[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True, help="Project name to delete")
    parser.add_argument("--sender", required=True, help="Sender requesting deletion (for permission check)")
    parser.add_argument("--dry-run", action="store_true", help="Count affected rows without making any DB changes")
    args = parser.parse_args()

    # Permission check via check_permission.py
    _perm = json.loads(_sp.run(
        [sys.executable, '/home/andrei/.openclaw/workspace/ringorag/check_permission.py',
         '--sender', args.sender, '--channel', getattr(args, 'channel', 'unknown'),
         '--operation', 'delete_project'],
        capture_output=True, text=True
    ).stdout)
    if not _perm.get('allowed'):
        print(json.dumps({"status": "error", "message": _perm.get('message', 'Permission denied')}))
        sys.exit(1)

    conn = psycopg2.connect(**cfg.pg_connect)
    conn.autocommit = False
    cur = conn.cursor()

    try:
        # Find target project
        project = find_project(cur, args.name)
        if not project:
            print(json.dumps({"status": "error", "message": f"Project not found: '{args.name}'"}))
            sys.exit(1)

        project_id, project_name = project

        # Protected project check
        if project_name.strip().lower() in PROTECTED_PROJECTS:
            print(json.dumps({"status": "error", "message": f"Project '{project_name}' is protected and cannot be deleted."}))
            sys.exit(1)

        # Find ToBeClassified
        tbc_id = find_tobeclassified(cur)

        if project_id == tbc_id:
            print(json.dumps({"status": "error", "message": "Cannot delete ToBeClassified — it is the fallback project."}))
            sys.exit(1)

        # --- DRY RUN MODE ---
        if args.dry_run:
            counts = {}

            cur.execute("SELECT COUNT(*) FROM ringorag.tasks WHERE project_id = %s", (project_id,))
            counts["tasks"] = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM ringorag.events WHERE project_id = %s", (project_id,))
            counts["events"] = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM ringorag.rag_documents WHERE project_id = %s", (project_id,))
            counts["rag_documents"] = cur.fetchone()[0]

            cur.execute(
                """
                SELECT COUNT(*) FROM ringorag.source_file_projects
                WHERE project_id = %s
                  AND source_file_id NOT IN (
                    SELECT source_file_id FROM ringorag.source_file_projects WHERE project_id = %s
                  )
                """,
                (project_id, tbc_id)
            )
            counts["source_file_projects"] = cur.fetchone()[0]

            cur.execute(
                """
                SELECT COUNT(*) FROM ringorag.source_file_projects
                WHERE project_id = %s
                  AND source_file_id IN (
                    SELECT source_file_id FROM ringorag.source_file_projects WHERE project_id = %s
                  )
                """,
                (project_id, tbc_id)
            )
            counts["source_file_projects_deduped"] = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM ringorag.stakeholder_projects WHERE project_id = %s", (project_id,))
            counts["stakeholder_projects_removed"] = cur.fetchone()[0]

            cur.execute(
                """
                SELECT COUNT(*) FROM ringorag.haystack_user_projects
                WHERE project_id = %s
                  AND user_id NOT IN (
                    SELECT user_id FROM ringorag.haystack_user_projects WHERE project_id = %s
                  )
                """,
                (project_id, tbc_id)
            )
            counts["haystack_user_projects"] = cur.fetchone()[0]

            cur.execute(
                "SELECT COUNT(*) FROM ringorag.pending_classification WHERE resolved_project_id = %s",
                (project_id,)
            )
            counts["pending_classification_reopened"] = cur.fetchone()[0]

            # No commit — just report
            print(json.dumps({
                "status": "dry_run",
                "project": project_name,
                "items_to_move": counts,
                "message": "Dry run complete. Run without --dry-run to confirm deletion."
            }))
            return

        # --- END DRY RUN ---

        moved = {}

        # Re-home tasks
        cur.execute("UPDATE ringorag.tasks SET project_id = %s WHERE project_id = %s", (tbc_id, project_id))
        moved["tasks"] = cur.rowcount

        # Re-home events
        cur.execute("UPDATE ringorag.events SET project_id = %s WHERE project_id = %s", (tbc_id, project_id))
        moved["events"] = cur.rowcount

        # Re-home rag_documents
        cur.execute("UPDATE ringorag.rag_documents SET project_id = %s WHERE project_id = %s", (tbc_id, project_id))
        moved["rag_documents"] = cur.rowcount

        # Re-home source_file_projects (skip duplicates — file may already be linked to ToBeClassified)
        cur.execute(
            """
            UPDATE ringorag.source_file_projects SET project_id = %s
            WHERE project_id = %s
              AND source_file_id NOT IN (
                SELECT source_file_id FROM ringorag.source_file_projects WHERE project_id = %s
              )
            """,
            (tbc_id, project_id, tbc_id)
        )
        moved["source_file_projects"] = cur.rowcount
        # Delete remaining (already linked to ToBeClassified)
        cur.execute("DELETE FROM ringorag.source_file_projects WHERE project_id = %s", (project_id,))
        moved["source_file_projects_deduped"] = cur.rowcount

        # Remove stakeholder_projects (stakeholder–project membership, no useful fallback)
        cur.execute("DELETE FROM ringorag.stakeholder_projects WHERE project_id = %s", (project_id,))
        moved["stakeholder_projects_removed"] = cur.rowcount

        # Re-home haystack_user_projects (skip duplicates)
        cur.execute(
            """
            UPDATE ringorag.haystack_user_projects SET project_id = %s
            WHERE project_id = %s
              AND (user_id) NOT IN (
                SELECT user_id FROM ringorag.haystack_user_projects WHERE project_id = %s
              )
            """,
            (tbc_id, project_id, tbc_id)
        )
        moved["haystack_user_projects"] = cur.rowcount
        cur.execute("DELETE FROM ringorag.haystack_user_projects WHERE project_id = %s", (project_id,))

        # NULL out resolved_project_id in pending_classification (don't re-point, mark as unresolved)
        cur.execute(
            "UPDATE ringorag.pending_classification SET resolved_project_id = NULL, status = 'pending' WHERE resolved_project_id = %s",
            (project_id,)
        )
        moved["pending_classification_reopened"] = cur.rowcount

        # Delete the project
        cur.execute("DELETE FROM ringorag.rag_projects WHERE id = %s", (project_id,))

        conn.commit()

        print(json.dumps({
            "status": "ok",
            "deleted_project": project_name,
            "moved_to": "ToBeClassified",
            "moved": moved
        }))

    except Exception as e:
        conn.rollback()
        print(json.dumps({"status": "error", "message": str(e)}))
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
