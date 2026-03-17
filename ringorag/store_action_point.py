#!/usr/bin/env python3
"""
store_action_point.py — Deterministic action point storage for Ringorag.

Usage:
    python3 store_action_point.py \
        --title "Check knowledge base functionality" \
        --project "Skilled Voice Agent" \
        --deadline "2026-03-11 09:00" \
        --channel telegram \
        --raw_text "we shall check how knowledge base is functioning"

Returns JSON: {"id": 5, "status": "ok", "title": "...", "project": "...", "deadline": "...", "haystack_doc_id": "..."}
On error:     {"status": "error", "message": "..."}
"""

import sys
import json
import argparse
import requests
from datetime import datetime, timedelta
import pytz

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2

AMS = pytz.timezone("Europe/Amsterdam")


def resolve_deadline(deadline_str: str) -> datetime:
    if not deadline_str:
        now = datetime.now(AMS)
        return (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0).astimezone(pytz.utc)

    dl = deadline_str.strip().lower()

    import re as _re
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


def index_to_haystack(raw_text: str, title: str, project_id: int, project_name: str,
                       channel: str, deadline_hint: str) -> str:
    """Index source message to Haystack. Returns doc_id string or 'haystack_unavailable'."""
    try:
        resp = requests.post(
            cfg.haystack_index,
            headers={**cfg.haystack_headers, "Content-Type": "application/json"},
            json={"documents": [{
                "content": raw_text or title,
                "meta": {
                    "project_id": project_id,
                    "rag_tag": project_name,
                    "rag_group": cfg.rag_group,
                    "source": f"action-point:{channel}",
                    "action_title": title,
                    "deadline_hint": deadline_hint or "none",
                    "channel": channel,
                }
            }]},
            timeout=30
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            return data.get("doc_id") or data.get("id") or "indexed"
        return "haystack_unavailable"
    except Exception:
        return "haystack_unavailable"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--deadline", default="")
    parser.add_argument("--channel", default="unknown")
    parser.add_argument("--raw_text", default="")
    parser.add_argument("--priority", default="medium", choices=["low", "medium", "high"])
    args = parser.parse_args()

    conn = None
    try:
        conn = psycopg2.connect(**cfg.pg_connect)

        project_id, project_name = find_project(conn, args.project)
        if not project_id:
            print(json.dumps({"status": "error", "message": f"Project not found: {args.project}"}))
            sys.exit(1)

        deadline_utc = resolve_deadline(args.deadline)
        deadline_ams = deadline_utc.astimezone(AMS)
        raw_text = (args.raw_text or "")[:500]

        # Index to Haystack → doc_id is the traceback reference to original message
        haystack_doc_id = index_to_haystack(
            raw_text=raw_text,
            title=args.title,
            project_id=project_id,
            project_name=project_name,
            channel=args.channel,
            deadline_hint=args.deadline,
        )

        raw_text_stored = f"[deadline_hint: {args.deadline or 'none—inferred'}] {raw_text}"

        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO ringorag.tasks
                    (project_id, title, deadline, priority, status,
                     source_channel, raw_text, haystack_doc_id, created_at, updated_at)
                VALUES (%s, %s, %s, %s, 'pending', %s, %s, %s, NOW(), NOW())
                RETURNING id
            """, (
                project_id,
                args.title.strip(),
                deadline_utc,
                args.priority,
                args.channel,
                raw_text_stored[:500],
                haystack_doc_id,
            ))
            task_id = cur.fetchone()[0]
            conn.commit()

        print(json.dumps({
            "status": "ok",
            "id": task_id,
            "title": args.title.strip(),
            "project": project_name,
            "deadline": deadline_ams.strftime("%Y-%m-%d %H:%M %Z"),
            "haystack_doc_id": haystack_doc_id,
        }))

    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))
        sys.exit(1)
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    main()
