#!/usr/bin/env python3
"""
delete_task.py — Remove a task from ringorag.tasks by ID.

Usage:
    python3 delete_task.py --id 4

Returns JSON: {"status": "ok", "id": 4, "title": "..."}
On error:     {"status": "error", "message": "..."}
"""

import sys
import json
import argparse
import subprocess as _sp

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True, type=int, help="Task ID to delete")
    parser.add_argument("--sender", default="unknown", help="Sender requesting deletion (for permission check)")
    args = parser.parse_args()

    _perm = json.loads(_sp.run(
        [sys.executable, '/home/andrei/.openclaw/workspace/ringorag/check_permission.py',
         '--sender', args.sender, '--channel', getattr(args, 'channel', 'unknown'),
         '--operation', 'delete_task'],
        capture_output=True, text=True
    ).stdout)
    if not _perm.get('allowed'):
        print(json.dumps({"status": "error", "message": _perm.get('message', 'Permission denied')}))
        sys.exit(1)

    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        with conn.cursor() as cur:
            cur.execute("SELECT id, title FROM ringorag.tasks WHERE id = %s", (args.id,))
            row = cur.fetchone()
            if not row:
                print(json.dumps({"status": "error", "message": f"Task {args.id} not found"}))
                sys.exit(1)
            task_id, title = row
            cur.execute("DELETE FROM ringorag.tasks WHERE id = %s", (args.id,))
            conn.commit()
        conn.close()
        print(json.dumps({"status": "ok", "id": task_id, "title": title}))
    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
