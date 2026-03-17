#!/usr/bin/env python3
"""
lookahead.py — Ringorag LOOKAHEAD pipeline.

Usage:
    python3 lookahead.py [project_name]

Output: JSON grouped by project with upcoming_tasks, blocked_tasks, events
"""

import sys
import json
import psycopg2
import psycopg2.extras
from collections import defaultdict

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg


def lookahead(project_name: str = None) -> dict:
    result = {
        "window_days": cfg.lookahead_days,
        "projects": {},
        "errors": [],
    }

    conn = psycopg2.connect(**cfg.pg_connect)
    try:
        project_id_filter = None
        if project_name:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM ringorag.rag_projects WHERE LOWER(name) = LOWER(%s) LIMIT 1",
                    (project_name,)
                )
                row = cur.fetchone()
                if not row:
                    result["errors"].append(f"Project '{project_name}' not found")
                    return result
                project_id_filter = row[0]

        days = cfg.lookahead_days

        # Upcoming tasks (deadline in window)
        upcoming_sql = f"""
            SELECT t.id, t.title, t.status, t.deadline, t.priority, t.project_id,
                   p.name AS project_name, s.name AS owner_name
            FROM ringorag.tasks t
            JOIN ringorag.rag_projects p ON p.id = t.project_id
            LEFT JOIN ringorag.stakeholders s ON s.id = t.owner_id
            WHERE t.deadline BETWEEN NOW() AND NOW() + INTERVAL '{days} days'
            {'AND t.project_id = %s' if project_id_filter else ''}
            ORDER BY t.deadline ASC
        """
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            if project_id_filter:
                cur.execute(upcoming_sql, (project_id_filter,))
            else:
                cur.execute(upcoming_sql)
            upcoming_tasks = [dict(r) for r in cur.fetchall()]

        # Blocked tasks (regardless of deadline)
        blocked_sql = f"""
            SELECT t.id, t.title, t.status, t.deadline, t.priority, t.project_id,
                   p.name AS project_name, s.name AS owner_name
            FROM ringorag.tasks t
            JOIN ringorag.rag_projects p ON p.id = t.project_id
            LEFT JOIN ringorag.stakeholders s ON s.id = t.owner_id
            WHERE t.status = 'blocked'
            {'AND t.project_id = %s' if project_id_filter else ''}
            ORDER BY t.deadline ASC NULLS LAST
        """
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            if project_id_filter:
                cur.execute(blocked_sql, (project_id_filter,))
            else:
                cur.execute(blocked_sql)
            blocked_tasks = [dict(r) for r in cur.fetchall()]

        # Upcoming events (date in window)
        events_sql = f"""
            SELECT e.id, e.title, e.date, e.description, e.project_id,
                   p.name AS project_name
            FROM ringorag.events e
            JOIN ringorag.rag_projects p ON p.id = e.project_id
            WHERE e.date BETWEEN CURRENT_DATE AND CURRENT_DATE + INTERVAL '{days} days'
            {'AND e.project_id = %s' if project_id_filter else ''}
            ORDER BY e.date ASC
        """
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            if project_id_filter:
                cur.execute(events_sql, (project_id_filter,))
            else:
                cur.execute(events_sql)
            events = [dict(r) for r in cur.fetchall()]

        # Group by project
        projects: dict = defaultdict(lambda: {"upcoming_tasks": [], "blocked_tasks": [], "events": []})

        for t in upcoming_tasks:
            projects[t["project_name"]]["upcoming_tasks"].append(t)

        for t in blocked_tasks:
            projects[t["project_name"]]["blocked_tasks"].append(t)

        for e in events:
            projects[e["project_name"]]["events"].append(e)

        result["projects"] = dict(projects)

    finally:
        conn.close()

    return result


if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else None
    out = lookahead(p)
    print(json.dumps(out, indent=2, default=str))
