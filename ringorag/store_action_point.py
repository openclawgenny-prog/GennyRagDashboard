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

Returns JSON: {"id": 5, "status": "ok", "title": "...", "project": "...", "deadline": "..."}
On error:     {"status": "error", "message": "..."}
"""

import sys
import json
import argparse
from datetime import datetime, timedelta
import pytz

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2

AMS = pytz.timezone("Europe/Amsterdam")


def resolve_deadline(deadline_str: str) -> datetime:
    """Parse deadline string into UTC datetime. Accepts ISO strings or keywords."""
    if not deadline_str:
        # Default: next day 09:00 Amsterdam
        now = datetime.now(AMS)
        tomorrow = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
        return tomorrow.astimezone(pytz.utc)

    dl = deadline_str.strip().lower()

    now = datetime.now(AMS)

    if dl in ("soon", "later", "check later", "+1h", "in a bit"):
        dt = now + timedelta(hours=1)
    elif dl in ("today", "eod", "end of day"):
        dt = now.replace(hour=17, minute=0, second=0, microsecond=0)
    elif dl in ("tomorrow", "tomorrow morning"):
        dt = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    elif dl in ("next week", "next monday"):
        days_ahead = (7 - now.weekday()) % 7 or 7  # days until next Monday
        dt = (now + timedelta(days=days_ahead)).replace(hour=9, minute=0, second=0, microsecond=0)
    elif dl in ("next month", "end of month"):
        if now.month == 12:
            dt = now.replace(year=now.year + 1, month=1, day=1, hour=9, minute=0, second=0, microsecond=0)
        else:
            dt = now.replace(month=now.month + 1, day=1, hour=9, minute=0, second=0, microsecond=0)
    else:
        # Try ISO parse
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(deadline_str.strip(), fmt)
                dt = AMS.localize(dt)
                return dt.astimezone(pytz.utc)
            except ValueError:
                continue
        # Fallback: next day 09:00
        dt = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)

    return dt.astimezone(pytz.utc)


def find_project_id(conn, project_name: str) -> tuple:
    """Find project_id by name (exact or case-insensitive). Returns (id, name) or (None, None)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, name FROM public.rag_projects WHERE LOWER(name) = LOWER(%s) LIMIT 1",
            (project_name,)
        )
        row = cur.fetchone()
        if row:
            return row[0], row[1]
        # Fuzzy: LIKE
        cur.execute(
            "SELECT id, name FROM public.rag_projects WHERE LOWER(name) LIKE LOWER(%s) LIMIT 1",
            (f"%{project_name}%",)
        )
        row = cur.fetchone()
        return (row[0], row[1]) if row else (None, None)


def main():
    parser = argparse.ArgumentParser(description="Store an action point into ringorag.tasks")
    parser.add_argument("--title", required=True, help="Action point title")
    parser.add_argument("--project", required=True, help="Project name")
    parser.add_argument("--deadline", default="", help="Deadline (ISO or keyword: tomorrow, next week, etc.)")
    parser.add_argument("--channel", default="unknown", help="Source channel (telegram/email/tui/...)")
    parser.add_argument("--raw_text", default="", help="Original message text (first 500 chars)")
    parser.add_argument("--priority", default="medium", choices=["low", "medium", "high"])

    args = parser.parse_args()

    result = {}

    try:
        conn = psycopg2.connect(**cfg.pg_connect)

        # Resolve project
        project_id, project_name = find_project_id(conn, args.project)
        if not project_id:
            print(json.dumps({"status": "error", "message": f"Project not found: {args.project}"}))
            sys.exit(1)

        # Resolve deadline
        deadline_utc = resolve_deadline(args.deadline)
        deadline_ams = deadline_utc.astimezone(AMS)

        # Insert
        raw_text = (args.raw_text or "")[:500]
        if args.deadline:
            raw_text_stored = f"[deadline_hint: {args.deadline}] {raw_text}"
        else:
            raw_text_stored = f"[deadline_hint: none — inferred next day 09:00] {raw_text}"

        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO ringorag.tasks
                    (project_id, title, deadline, priority, status, source_channel, raw_text, created_at, updated_at)
                VALUES
                    (%s, %s, %s, %s, 'pending', %s, %s, NOW(), NOW())
                RETURNING id
            """, (
                project_id,
                args.title.strip(),
                deadline_utc,
                args.priority,
                args.channel,
                raw_text_stored[:500],
            ))
            task_id = cur.fetchone()[0]
            conn.commit()

        result = {
            "status": "ok",
            "id": task_id,
            "title": args.title.strip(),
            "project": project_name,
            "deadline": deadline_ams.strftime("%Y-%m-%d %H:%M %Z"),
        }

    except Exception as e:
        result = {"status": "error", "message": str(e)}
        sys.exit(1)
    finally:
        try:
            conn.close()
        except Exception:
            pass

    print(json.dumps(result))


if __name__ == "__main__":
    main()
