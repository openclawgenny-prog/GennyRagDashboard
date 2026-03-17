#!/usr/bin/env python3
"""
set_project_deadline.py — Set a project deadline and record it as an event.

Usage:
    python3 set_project_deadline.py --project "Realestate voice agent" --deadline "in 2 weeks"
    python3 set_project_deadline.py --project "Realestate voice agent" --deadline "in 2 weeks" --start-hint "next days"

Returns JSON:
    {"status": "ok", "project": "...", "deadline": "YYYY-MM-DD", "event_id": N}
On error:
    {"status": "error", "message": "..."}
"""

import sys
import json
import argparse
import subprocess as _sp
import subprocess
from datetime import datetime, timedelta
import pytz

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2

AMS = pytz.timezone("Europe/Amsterdam")


def resolve_deadline(deadline_str: str) -> datetime:
    import re as _re

    if not deadline_str:
        now = datetime.now(AMS)
        return (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0).astimezone(pytz.utc)

    dl = deadline_str.strip().lower()

    _in_pattern = _re.match(r'in\s+(\d+)\s+(day|days|week|weeks|month|months)', dl)
    if _in_pattern:
        n = int(_in_pattern.group(1))
        unit = _in_pattern.group(2)
        now = datetime.now(AMS)
        if 'day' in unit:
            dt = now + timedelta(days=n)
        elif 'week' in unit:
            dt = now + timedelta(weeks=n)
        else:  # months
            month = now.month + n
            year = now.year + (month - 1) // 12
            month = ((month - 1) % 12) + 1
            dt = now.replace(year=year, month=month)
        return dt.replace(hour=9, minute=0, second=0, microsecond=0).astimezone(pytz.utc)

    now = datetime.now(AMS)

    if dl in ("soon", "later", "check later", "+1h", "in a bit", "in a day"):
        dt = now + timedelta(hours=1)
    elif dl in ("in a week",):
        dt = now + timedelta(weeks=1)
        dt = dt.replace(hour=9, minute=0, second=0, microsecond=0)
        return dt.astimezone(pytz.utc)
    elif dl in ("in a month",):
        month = now.month + 1
        year = now.year + (month - 1) // 12
        month = ((month - 1) % 12) + 1
        dt = now.replace(year=year, month=month, hour=9, minute=0, second=0, microsecond=0)
        return dt.astimezone(pytz.utc)
    elif dl in ("today", "eod", "end of day"):
        dt = now.replace(hour=17, minute=0, second=0, microsecond=0)
    elif dl in ("tomorrow", "tomorrow morning"):
        dt = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    elif dl in ("next week", "next monday"):
        days_ahead = (7 - now.weekday()) % 7 or 7
        dt = (now + timedelta(days=days_ahead)).replace(hour=9, minute=0, second=0, microsecond=0)
    elif dl in ("next month", "end of month"):
        if now.month == 12:
            dt = now.replace(year=now.year + 1, month=1, day=1, hour=9, minute=0, second=0, microsecond=0)
        else:
            dt = now.replace(month=now.month + 1, day=1, hour=9, minute=0, second=0, microsecond=0)
    else:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                dt = AMS.localize(datetime.strptime(deadline_str.strip(), fmt))
                return dt.astimezone(pytz.utc)
            except ValueError:
                continue
        dt = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)

    return dt.astimezone(pytz.utc)


def find_project(conn, project_name: str) -> tuple:
    with conn.cursor() as cur:
        cur.execute("SELECT id, name FROM ringorag.rag_projects WHERE LOWER(name) = LOWER(%s) LIMIT 1", (project_name,))
        row = cur.fetchone()
        if row:
            return row
        cur.execute("SELECT id, name FROM ringorag.rag_projects WHERE LOWER(name) LIKE LOWER(%s) LIMIT 1", (f"%{project_name}%",))
        row = cur.fetchone()
        return row if row else (None, None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True, help="Project name (exact or partial match)")
    parser.add_argument("--deadline", required=True, help="Deadline phrase (e.g. 'in 2 weeks', 'next Monday')")
    parser.add_argument("--start-hint", default="", help="Optional start date hint for action point")
    parser.add_argument("--sender", default="unknown", help="Sender requesting deadline change (for permission check)")
    args = parser.parse_args()

    _perm = json.loads(_sp.run(
        [sys.executable, '/home/andrei/.openclaw/workspace/ringorag/check_permission.py',
         '--sender', args.sender, '--channel', getattr(args, 'channel', 'unknown'),
         '--operation', 'set_project_deadline'],
        capture_output=True, text=True
    ).stdout)
    if not _perm.get('allowed'):
        print(json.dumps({"status": "error", "message": _perm.get('message', 'Permission denied')}))
        sys.exit(1)

    conn = None
    try:
        conn = psycopg2.connect(**cfg.pg_connect)

        project_id, project_name = find_project(conn, args.project)
        if not project_id:
            print(json.dumps({"status": "error", "message": f"Project not found: {args.project}"}))
            sys.exit(1)

        deadline_dt = resolve_deadline(args.deadline)
        deadline_date = deadline_dt.astimezone(AMS).date()

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO ringorag.events (project_id, title, description, date, source, created_at)
                VALUES (%s, 'Project deadline', %s, %s, 'project-management', NOW())
                RETURNING id
                """,
                (project_id, args.deadline, deadline_date)
            )
            event_id = cur.fetchone()[0]
            conn.commit()

        result = {
            "status": "ok",
            "project": project_name,
            "deadline": str(deadline_date),
            "event_id": event_id,
        }

        # Optionally add an action point if a start hint is given
        if args.start_hint:
            script = "/home/andrei/.openclaw/workspace/ringorag/store_action_point.py"
            cmd = [
                sys.executable, script,
                "--title", f"Start work on {project_name} (deadline: {deadline_date})",
                "--project", project_name,
                "--deadline", args.start_hint,
                "--channel", "project-management",
                "--raw_text", f"Project deadline set: {args.deadline}. Start hint: {args.start_hint}",
            ]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                ap_result = json.loads(proc.stdout.strip())
                result["action_point"] = ap_result
            except Exception as e:
                result["action_point_error"] = str(e)

        print(json.dumps(result))

    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))
        sys.exit(1)
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    main()
